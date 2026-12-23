#!/usr/bin/env python3
"""Stage externally prequalified prospects and collect bounded public contact evidence."""
import argparse,csv,hashlib,ipaddress,json,re,socket,time
from datetime import datetime,timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError,URLError
from urllib.parse import urljoin,urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler

EMAIL=re.compile(r"[A-Z0-9.!#$%&'*+/=?^`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+",re.I)
PHONE=re.compile(r"(?:\+?1[ .-]?)?(?:\(?\d{3}\)?[ .-]?)\d{3}[ .-]\d{4}",re.I)
ROLE=r"owner|co-owner|founder|co-founder|president|chief executive officer|\bceo\b|managing partner|general manager|principal"
PERSON=r"[A-Z][A-Za-z’'.-]+(?:\s+[A-Z][A-Za-z’'.-]+){1,3}"
ROLE_FIRST=re.compile(rf"\b(?P<role>{ROLE})\b\s*(?:is\s+|[:\-–—|]\s*)?(?P<name>{PERSON})",re.I)
NAME_FIRST=re.compile(rf"(?P<name>{PERSON})\s*(?:,|\||[–—-]|\bis\s+(?:the\s+)?)\s*(?P<role>{ROLE})\b",re.I)
HINT=re.compile(r"contact|about|team|staff|leadership|company",re.I)
STATES={"AL":"Alabama","AK":"Alaska","AZ":"Arizona","AR":"Arkansas","CA":"California","CO":"Colorado","CT":"Connecticut","DE":"Delaware","FL":"Florida","GA":"Georgia","HI":"Hawaii","ID":"Idaho","IL":"Illinois","IN":"Indiana","IA":"Iowa","KS":"Kansas","KY":"Kentucky","LA":"Louisiana","ME":"Maine","MD":"Maryland","MA":"Massachusetts","MI":"Michigan","MN":"Minnesota","MS":"Mississippi","MO":"Missouri","MT":"Montana","NE":"Nebraska","NV":"Nevada","NH":"New Hampshire","NJ":"New Jersey","NM":"New Mexico","NY":"New York","NC":"North Carolina","ND":"North Dakota","OH":"Ohio","OK":"Oklahoma","OR":"Oregon","PA":"Pennsylvania","RI":"Rhode Island","SC":"South Carolina","SD":"South Dakota","TN":"Tennessee","TX":"Texas","UT":"Utah","VT":"Vermont","VA":"Virginia","WA":"Washington","WV":"West Virginia","WI":"Wisconsin","WY":"Wyoming","DC":"District of Columbia"}
def host(url):
 h=(urlsplit(url).hostname or "").lower().rstrip(".")
 return h[4:] if h.startswith("www.") else h
def public(h):
 try:
  rows=socket.getaddrinfo(h,None,type=socket.SOCK_STREAM)
  return bool(rows) and all(ipaddress.ip_address(x[4][0]).is_global for x in rows)
 except (OSError,ValueError): return False
class Redirect(HTTPRedirectHandler):
 def __init__(self,allowed): self.allowed=allowed
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  if urlsplit(newurl).scheme not in {"http","https"} or host(newurl)!=self.allowed or not public(self.allowed):
   raise URLError("cross-site or non-public redirect blocked")
  return super().redirect_request(req,fp,code,msg,headers,newurl)
class Parser(HTMLParser):
 def __init__(self,url):
  super().__init__(convert_charrefs=True); self.url=url; self.text=[]; self.links=[]; self.emails=[]; self.phones=[]; self.title=[]; self.in_title=False; self.in_script=False; self.anchor=None; self.site=""
 def handle_starttag(self,tag,attrs):
  a={k.lower():(v or "") for k,v in attrs}
  if tag=="title": self.in_title=True
  if tag=="script": self.in_script=True
  if tag=="meta" and (a.get("property") or a.get("name","")).lower() in {"og:site_name","application-name"}: self.site=a.get("content","")[:180]
  if tag=="a" and a.get("href"):
   href=urljoin(self.url,a["href"]); self.anchor={"href":href,"text":""}
   if href.lower().startswith("mailto:"): self.emails+=EMAIL.findall(href[7:].split("?",1)[0])
   if href.lower().startswith("tel:"): self.phones.append(href[4:].split("?",1)[0])
 def handle_endtag(self,tag):
  if tag=="title": self.in_title=False
  if tag=="script": self.in_script=False
  if tag=="a" and self.anchor: self.links.append(self.anchor); self.anchor=None
 def handle_data(self,data):
  if self.in_title:self.title.append(data)
  if not self.in_script:
   self.text.append(data); self.emails+=EMAIL.findall(data); self.phones+=PHONE.findall(data)
   if self.anchor:self.anchor["text"]+=" "+data
def get_page(url,allowed):
 if host(url)!=allowed or not public(allowed): return None,url,"blocked_nonpublic_or_cross_site"
 try:
  req=Request(url,headers={"User-Agent":"HometownRedesignProspectEnrichment/1.0","Accept":"text/html,application/xhtml+xml"})
  with build_opener(Redirect(allowed)).open(req,timeout=8) as r:
   final=r.geturl()
   if host(final)!=allowed:return None,final,"cross_site_redirect"
   if "html" not in r.headers.get("Content-Type","").lower():return None,final,"non_html_response"
   body=r.read(1000001); p=Parser(final);p.feed(body.decode(r.headers.get_content_charset() or "utf-8",errors="replace"))
   return p,final,"ok"
 except HTTPError as e:return None,url,"http_"+str(e.code)
 except Exception as e:return None,url,type(e).__name__+":"+str(e)[:100]
def full_location(s):
 if "," not in (s or ""):return (s or "").strip()
 c,st=s.rsplit(",",1);st=st.strip();return c.strip()+", "+STATES.get(st.upper(),st)
def enrich(row):
 url=(row.get("lead_website") or "").strip()
 if urlsplit(url).scheme not in {"http","https"} or not urlsplit(url).hostname:return {"enrichment_status":"invalid_url"}
 allowed=host(url); queue=[url]; seen=set(); pages=[]; emails=[]; phones=[]; names=[]; title=""
 statuses=[]
 while queue and len(pages)<3:
  target=queue.pop(0)
  if target in seen:continue
  seen.add(target);p,final,status=get_page(target,allowed);statuses.append(status)
  if not p:continue
  pages.append(final); title=title or p.site or "".join(p.title).strip()[:180]
  emails += [(x.strip().strip(".,;:<>\"'()[]{}").lower(),final) for x in p.emails]
  phones += [(x.strip(),final) for x in p.phones]
  for line in p.text:
   for m in list(ROLE_FIRST.finditer(line))+list(NAME_FIRST.finditer(line)):names.append((m.group("name")+", "+m.group("role").title(),final))
  if len(pages)==1:
   queue += [x["href"] for x in p.links if host(x["href"])==allowed and HINT.search(x["href"]+" "+x["text"])]
 def unique(items):
  out=[];seen=set()
  for value,source in items:
   k=value.casefold()
   if value and k not in seen:seen.add(k);out.append((value,source))
  return out
 es=unique([(v,s) for v,s in emails if EMAIL.fullmatch(v)]); ps=unique(phones); ns=unique(names)
 return {"enrichment_status":"complete" if es and ps else "partial" if es or ps else "not_found",
  "business_name_candidate":title,"email":es[0][0] if es else "","ContactSource":es[0][1] if es else "",
  "phone":ps[0][0] if ps else "","phone_source_url":ps[0][1] if ps else "",
  "contact_name":ns[0][0] if ns else "n/a","contact_name_source_url":ns[0][1] if ns else "",
  "email_candidates":" | ".join(x[0] for x in es[:8]),"phone_candidates":" | ".join(x[0] for x in ps[:8]),
  "pages_inspected":" | ".join(pages),"fetch_statuses":" | ".join(statuses)}
def run(source,outdir,do_enrich):
 raw=source.read_bytes(); digest=hashlib.sha256(raw).hexdigest()
 rows=list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))
 required={"lead_website","lead_city","scan_id","scan_site_score","technical_problem_score","scan_created_at"}
 if not rows or not required.issubset(rows[0]):raise ValueError("Source CSV is missing required columns")
 if len(rows)!=69 or len({r["lead_website"].strip().lower() for r in rows})!=69:raise ValueError("Expected exactly 69 unique source websites")
 outdir.mkdir(parents=True,exist_ok=True);prospects=[];queue=[];stamp=datetime.now(timezone.utc).isoformat()
 for i,row in enumerate(rows,1):
  e=enrich(row) if do_enrich else {"enrichment_status":"not_run","contact_name":"n/a"}
  rec={"source_index":row.get("index") or str(i),"business_name":"","business_name_candidate":e.get("business_name_candidate",""),"category":"",
   "location":full_location(row["lead_city"]),"website_url":row["lead_website"],"email":e.get("email",""),"phone":e.get("phone",""),
   "contact_name":e.get("contact_name","n/a"),"contact_status":e.get("enrichment_status","not_run"),"ContactSource":e.get("ContactSource",""),
   "phone_source_url":e.get("phone_source_url",""),"contact_name_source_url":e.get("contact_name_source_url",""),
   "email_candidates":e.get("email_candidates",""),"phone_candidates":e.get("phone_candidates",""),"pages_inspected":e.get("pages_inspected",""),
   "fetch_statuses":e.get("fetch_statuses",""),"enrichment_checked_at_utc":stamp,"external_technical_problem_score":row.get("technical_problem_score",""),
   "external_scan_site_score":row.get("scan_site_score",""),"external_scan_id":row.get("scan_id",""),"external_scan_created_at":row.get("scan_created_at",""),
   "external_source_csv_sha256":digest,"qualification_source":"public_website_quality_report_69_site_list",
   "qualification_status":"prequalified_external_pending_contact_review","internal_visual_assessment_status":"not_assessed",
   "score":"","average_factor_points_json":"","provisional_outcome":"","final_outcome":"","assessment_state":"external_prequalified_not_visually_assessed"}
  prospects.append(rec);queue.append({k:rec.get(k,"") for k in ["source_index","business_name_candidate","location","website_url","email","phone","contact_name","contact_status","ContactSource","phone_source_url","contact_name_source_url","pages_inspected"]}|{"manual_review_required":str(not bool(rec["business_name_candidate"] and rec["email"] and rec["phone"])).lower()})
 fields=list(prospects[0])
 def write(name,records,columns):
  with (outdir/name).open("w",encoding="utf-8-sig",newline="") as f:w=csv.DictWriter(f,fieldnames=columns,extrasaction="ignore");w.writeheader();w.writerows(records)
 write("PREQUALIFIED_PROSPECTS.csv",prospects,fields);write("CONTACT_ENRICHMENT_QUEUE.csv",queue,list(queue[0]))
 report={"source_sha256":digest,"source_rows":69,"imported_rows":len(prospects),"enrichment_enabled":do_enrich,
  "enrichment_status_counts":{s:sum(x["contact_status"]==s for x in prospects) for s in sorted({x["contact_status"] for x in prospects})},
  "internal_visual_assessments_created":0,"internal_scores_created":0,"high_medium_csv_modified":False,"generated_at_utc":stamp,
  "policy":"External evidence remains separate. No internal visual scores, replicates, factor JSON, or High/Medium outcomes are fabricated."}
 (outdir/"IMPORT_REPORT.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8");return report
def main():
 p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--outdir",type=Path,required=True);p.add_argument("--skip-enrichment",action="store_true");a=p.parse_args()
 print(json.dumps(run(a.source,a.outdir,not a.skip_enrichment),indent=2))
if __name__=="__main__":main()
