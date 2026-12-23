#!/usr/bin/env python3
"""Recover contact evidence for prospects whose first-pass website enrichment found nothing.

All outputs are review candidates. Directory search snippets are never promoted to verified
business facts, and this tool never changes internal visual scores or the original import.
"""
import argparse, csv, json, re, time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

from tools.import_prequalified_prospects import enrich

class SearchResults(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items=[]
        self.current=None
        self.capture=None
        self.buffer=[]
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        classes=(a.get("class") or "").split()
        if tag=="a" and "result__a" in classes:
            self.current={"title":"","url":a.get("href",""),"snippet":""}
            self.capture="title"; self.buffer=[]
        elif "result__snippet" in classes:
            self.capture="snippet"; self.buffer=[]
    def handle_data(self, data):
        if self.capture: self.buffer.append(data)
    def handle_endtag(self, tag):
        if self.capture=="title" and tag=="a" and self.current:
            self.current["title"]=" ".join(" ".join(self.buffer).split())
            self.capture=None; self.buffer=[]
        elif self.capture=="snippet" and tag=="div":
            if self.current:
                self.current["snippet"]=" ".join(" ".join(self.buffer).split())
                self.items.append(self.current); self.current=None
            self.capture=None; self.buffer=[]

def not_found_rows(rows):
    selected=[r for r in rows if (r.get("contact_status") or "").strip().lower()=="not_found"]
    urls=[(r.get("website_url") or "").strip().lower() for r in selected]
    if len(selected)!=17 or len(set(urls))!=17:
        raise ValueError(f"Expected exactly 17 unique not_found prospects; found {len(selected)} rows / {len(set(urls))} unique URLs")
    return selected

def search_web(query):
    url="https://html.duckduckgo.com/html/?"+urlencode({"q":query})
    req=Request(url,headers={"User-Agent":"Mozilla/5.0 (compatible; HometownRedesignRecovery/1.0)","Accept":"text/html"})
    try:
        with urlopen(req,timeout=12) as response:
            raw=response.read(750000).decode("utf-8",errors="replace")
        parser=SearchResults(); parser.feed(raw)
        return parser.items[:6], "ok"
    except HTTPError as exc:
        return [], "http_"+str(exc.code)
    except Exception as exc:
        return [], type(exc).__name__+":"+str(exc)[:120]

def url_variants(value):
    parts=urlsplit(value if "://" in value else "https://"+value)
    host=(parts.hostname or "").lower()
    if host.startswith("www."): host=host[4:]
    candidates=[value, "https://"+host, "https://www."+host, "http://"+host, "http://www."+host]
    out=[]
    for item in candidates:
        if item and item not in out: out.append(item)
    return out[:4]

def recover(row, previous):
    website=row.get("website_url","")
    location=row.get("location","")
    retry_results=[]
    for candidate in url_variants(website):
        result=enrich({"lead_website":candidate,"lead_city":location})
        retry_results.append(result)
        if result.get("email") or result.get("phone"):
            break
    best=next((x for x in retry_results if x.get("email") or x.get("phone")), retry_results[-1] if retry_results else {})
    directory=[]
    search_status=[]
    domain=(urlsplit(website if "://" in website else "https://"+website).hostname or "").removeprefix("www.")
    for query in [f'"{domain}" "{location}" business contact', f'"{domain}" phone email']:
        hits,status=search_web(query); search_status.append(status)
        for hit in hits:
            hit["query"]=query
            directory.append(hit)
        time.sleep(1.0)
    seen=set(); unique=[]
    for hit in directory:
        key=hit.get("url","")
        if key and key not in seen:
            seen.add(key); unique.append(hit)
    found=bool(best.get("email") or best.get("phone"))
    status="website_retry_found" if found else "directory_candidates_found" if unique else "still_unresolved"
    return {
        "source_index":row.get("source_index",""),"location":location,"website_url":website,
        "prior_fetch_statuses":previous.get("fetch_statuses",""),
        "recovery_status":status,"retry_business_name_candidate":best.get("business_name_candidate",""),
        "retry_email_candidate":best.get("email",""),"retry_email_source_url":best.get("ContactSource",""),
        "retry_phone_candidate":best.get("phone",""),"retry_phone_source_url":best.get("phone_source_url",""),
        "retry_contact_name_candidate":best.get("contact_name","n/a"),
        "retry_contact_name_source_url":best.get("contact_name_source_url",""),
        "retry_pages_inspected":best.get("pages_inspected",""),
        "retry_fetch_statuses":" | ".join(x.get("fetch_statuses","") for x in retry_results),
        "directory_result_count":len(unique),"directory_search_statuses":" | ".join(search_status),
        "manual_review_required":"true"
    }, unique

def run(queue_path, prospects_path, outdir):
    with queue_path.open(encoding="utf-8-sig",newline="") as f: queue=list(csv.DictReader(f))
    with prospects_path.open(encoding="utf-8-sig",newline="") as f: prospects=list(csv.DictReader(f))
    selected=not_found_rows(queue)
    by_url={(r.get("website_url") or "").strip().lower():r for r in prospects}
    if any((r.get("website_url") or "").strip().lower() not in by_url for r in selected):
        raise ValueError("A not_found queue URL is missing from PREQUALIFIED_PROSPECTS.csv")
    outdir.mkdir(parents=True,exist_ok=True)
    recovery=[]; evidence=[]
    for row in selected:
        url=(row.get("website_url") or "").strip().lower()
        result,hits=recover(row,by_url[url]); recovery.append(result)
        for n,hit in enumerate(hits,1):
            evidence.append({"source_index":row.get("source_index",""),"website_url":row.get("website_url",""),
                "location":row.get("location",""),"result_number":n,"result_title":hit.get("title",""),
                "result_url":hit.get("url",""),"result_snippet":hit.get("snippet",""),"search_query":hit.get("query",""),
                "evidence_status":"unverified_search_candidate"})
    def write(name,records):
        if not records: return
        with (outdir/name).open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(records[0]));w.writeheader();w.writerows(records)
    write("RECOVERY_QUEUE.csv",recovery)
    write("RECOVERY_SEARCH_EVIDENCE.csv",evidence)
    counts={s:sum(r["recovery_status"]==s for r in recovery) for s in sorted({r["recovery_status"] for r in recovery})}
    report={"input_not_found_rows":len(selected),"unique_sites_processed":len(recovery),"recovery_status_counts":counts,
        "directory_search_results":len(evidence),"verified_contacts_created":0,"internal_visual_assessments_created":0,
        "internal_scores_created":0,"high_medium_csv_modified":False,
        "generated_at_utc":datetime.now(timezone.utc).isoformat(),
        "policy":"Website retry evidence and directory search results are candidates for manual verification only. Original import and internal scoring files are not modified."}
    (outdir/"RECOVERY_REPORT.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    return report

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--queue",type=Path,required=True)
    p.add_argument("--prospects",type=Path,required=True)
    p.add_argument("--outdir",type=Path,required=True)
    a=p.parse_args(); print(json.dumps(run(a.queue,a.prospects,a.outdir),indent=2))
if __name__=="__main__": main()
