/* The official list stands on its own. Supply and packaging add context only
   after independent verification. Never infer individual eligibility. */
(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const query = byId("q"), results = byId("results");
  const pageSize = 20;
  const expectedRows = "c0be58b5e5430604e6c5756cb6db8638d03891335d1ed45eb06f33863da92bbb";
  const expectedSource = "f1592c1f1c9b5a1390528607dd25e7aa9a299aec513eec200002c3a295ab699e";
  const columns = ["薬価基準収載\n医薬品コード","YJコード","品名","成分名","規格","メーカー名",
    "薬価","対象医薬品の価格の４分の１","保険外併用療養費の算出に用いる価格"];
  const shape = /^\d{7}[A-Z]\d{4}$/;
  const nf = s => s.normalize("NFKC").trim();
  const norm = s => nf(s).toLowerCase()
    .replace(/[ぁ-ゖ]/g,c => String.fromCharCode(c.charCodeAt(0)+96))
    .replace(/[‐‑‒–—−]/g,"-").replace(/[\s「」『』・]/g,"")
    .replace(/([ァ-ヶ])-(?=[a-z])/g,"$1");
  const num = n => n.toLocaleString("ja-JP");
  const iso = s => typeof s === "string" && /^\d{4}-\d\d-\d\d$/.test(s)
    && Number.isFinite(Date.parse(s)) && new Date(s).toISOString().slice(0,10) === s;
  const jst = () => new Date(Date.now()+9*3600000).toISOString().slice(0,10);
  function period(){
    byId("period").textContent = jst() < "2027-03-01"
      ? "2027年3月1日開始予定　現在、この制度による追加負担はありません。"
      : "制度の開始予定日は2027年3月1日です。施行状況と適用条件を厚労省の案内でご確認ください。";
  }
  period();
  document.addEventListener("visibilitychange", period);
  window.addEventListener("pageshow",period);
  setInterval(period,60000);

  function check(ok) { if(!ok) throw new Error("invalid reference"); }
  const decode = bytes => new TextDecoder("utf-8",{fatal:true}).decode(bytes);
  async function digest(bytes){
    const hash = await crypto.subtle.digest("SHA-256",bytes);
    return Array.from(new Uint8Array(hash), b=>b.toString(16).padStart(2,"0")).join("");
  }
  async function read(path, hash){
    const controller=new AbortController();
    const timer=setTimeout(()=>controller.abort(),15000);
    try {
      const res=await fetch(path,{cache:"no-cache",redirect:"error",signal:controller.signal});
      check(res.ok && res.headers.get("X-DSN-Source")!=="cache");
      const bytes=await res.arrayBuffer();
      if(hash) check(await digest(bytes)===hash);
      return decode(bytes);
    } finally {clearTimeout(timer);}
  }

  let entries, supply, supplyFailed=false, composing=false, sequence=0;
  let matches=[], shown=0, exactYj="";
  async function catalog(){
    const doc=JSON.parse(await read("./list.json"));
    check(doc.schema===1 && doc.source===byId("source").href && doc.sha256===expectedSource
      && JSON.stringify(doc.columns)===JSON.stringify(columns)
      && doc.published==="2026-09-30" && doc.verified==="2026-12-25"
      && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+09:00$/.test(doc.retrieved)
      && iso(doc.retrieved.slice(0,10)) && Number.isFinite(Date.parse(doc.retrieved))
      && doc.retrieved.slice(0,10)>=doc.verified && Array.isArray(doc.rows) && doc.rows.length===1042);
    check(doc.rowsSha256===expectedRows && await digest(new TextEncoder().encode(JSON.stringify(doc.rows)))===expectedRows);
    const ids=new Set();
    const list=doc.rows.map(row=>{
      check(row.length===9 && row.every(v=>typeof v==="string" && v.trim()) &&
        shape.test(row[1]) && !ids.has(row[1]));
      ids.add(row[1]);
      const terms=row.slice(2,6).map(norm);
      // Allow "ロキソニン60mg" without conflating different strengths.
      terms.push(terms[0].replace(/(錠|カプセル)(?=\d)/g,""));
      return {row,terms};
    });
    byId("record").textContent="対象薬リスト（別添1）　"+doc.published+"付事務連絡 ／ 制度ページ更新 "+doc.verified+
      " ／ 取得 "+doc.retrieved.slice(0,19).replace("T"," ")+"（日本時間） ／ ファイル SHA-256 "+doc.sha256;
    byId("status").textContent="制度案内 "+doc.verified+" 更新　別添1 "+doc.published+" 付";
    return list;
  }

  // Quoted CSV fields can contain newlines and escaped quotes. Do not silently
  // drop malformed rows or treat an unreadable file as zero matches.
  function supplyRows(csv){
    const rows=[];
    let row=[],field="",quoted=false,closed=false;
    for(let i=0;i<csv.length;i++){
      const c=csv[i];
      if(quoted){
        if(c!=='"') field+=c;
        else if(csv[i+1]==='"'){field+='"';i++;}
        else {quoted=false;closed=true;}
      } else if(c===','||c==='\n'||c==='\r'){
        row.push(field);field="";closed=false;
        if(c!==','){
          rows.push(row);row=[];
          if(c==='\r' && csv[i+1]==='\n') i++;
        }
      } else if(c==='"'){
        check(!field && !closed); quoted=true;
      } else { check(!closed);field+=c; }
    }
    check(!quoted);
    if(row.length || field){row.push(field);rows.push(row);}
    const header=rows.shift();
    // Match the existing supply contract. Only the narrower formal YJ format can join.
    const statuses=new Set(["①通常出荷","②限定出荷（自社の事情）","③限定出荷（他社品の影響）","④限定出荷（その他）","⑤供給停止"]);
    const volumes=new Set(["Aプラス．出荷量増加","A．出荷量通常","B．出荷量減少","C．出荷停止","D．薬価削除予定","－"]);
    const seen=new Set();
    const required=["YJコード","商品名","規格","製造メーカー","販売メーカー","供給状況","代替候補"];
    const indexes=required.map(h=>header.indexOf(h));
    check(indexes.every(i=>i>=0) && new Set(header).size===header.length && rows.length>=10000 && rows.length<=30000);
    const items=new Map();
    for(const fields of rows){
      check(fields.length===header.length);
      const [yj,name,spec,maker,seller,status,info]=indexes.map(i=>fields[i]);
      check(/^(?:[0-9A-Z]{12}|X[0-9]{5})$/.test(yj) && !seen.has(yj) && name && statuses.has(status));
      seen.add(yj);
      if(!shape.test(yj)) continue;
      const detail=info.match(/出荷量状況:\s*(.*)$/)?.[1].trim();
      check(volumes.has(detail));
      const volume=detail.match(/^([BC])．/)?.[1];
      items.set(yj,{name,spec,maker,seller,status,volume});
    }
    check(items.size>0);
    return items;
  }
  async function loadSupply(){
    const manifest=JSON.parse(await read("../public-data-manifest.json"));
    check(manifest.schema_version===1 && /^[0-9a-f]{40}$/.test(manifest.source_commit));
    const file=async name=>{
      const hash=manifest.files[name]?.sha256;
      check(/^[a-f0-9]{64}$/.test(hash));
      return read("../"+name,hash);
    };
    const [version,csv]=await Promise.all([file("version.json"),file("drugs_app_ready.csv")]);
    const date=JSON.parse(version).mhlw_excel_date;
    check(iso(date) && date<=jst());
    const items=supplyRows(csv);
    check(entries.some(e=>items.has(e.row[1])));
    return {items,date};
  }
  function showSupply(node){
    const yj=node.dataset.yj, box=node.querySelector(".availability");
    if(!supply){
      box.textContent=supplyFailed?"供給データを確認できません":"供給データを照合中";
      return;
    }
    const med=supply.items.get(yj);
    if(!med){box.textContent="供給データとの照合なし";return;}
    const link=document.createElement("a");
    link.href="../#q="+yj;
    link.textContent="供給情報を見る";
    link.setAttribute("aria-label",med.name+"の供給情報を見る");
    const tag=document.createElement("span");
    const status=med.status.replace(/^[①-⑤]/,"");
    tag.textContent=status || "区分未確認";
    tag.className="category "+(status==="通常出荷"?"normal":status==="供給停止"?"stopped":status.startsWith("限定出荷")?"limited":"");
    box.replaceChildren(tag);
    // 供給区分と出荷量は別。通常出荷でも減少・停止なら既存検索と同じ注意を併記する。
    if(status==="通常出荷" && med.volume){
      const volume=document.createElement("span");
      volume.className="volume";
      volume.textContent=med.volume==="B"?"出荷量減少":"出荷量：停止";
      box.append(volume);
    }
    box.append(link);
  }
  function renderSupply(){
    const count=byId("supplyCount");
    if(supply){
      const n=entries.filter(e=>supply.items.has(e.row[1])).length;
      const total=document.createElement("span");
      total.textContent="一致 "+num(n)+"品目・未照合 "+num(entries.length-n)+"品目";
      count.replaceChildren("供給原表 "+supply.date+" 基準　",total);
    } else {
      count.textContent=supplyFailed?"供給データを確認できません。対象医薬品リストだけを表示しています。":"供給データを照合しています。";
    }
    for(const child of results.children) showSupply(child);
  }

  function entry({row}){
    const [code,yj,name,ingredient,spec,maker,...prices]=row;
    const card=byId("row").content.firstElementChild.cloneNode(true);
    card.dataset.yj=yj;
    card.querySelector("h3").textContent=nf(name);
    card.querySelector(".maker").textContent=nf(spec)+"　／　"+maker;
    card.querySelector(".ingredient").textContent="成分　"+nf(ingredient);
    card.querySelectorAll("bdi").forEach((e,i)=>e.textContent=i?code:yj);
    card.querySelector(".price-unit").textContent="2026年9月30日付 別添1　規格単位 "+nf(spec)+" あたり";
    card.querySelectorAll("dd").forEach((e,i)=>e.textContent=prices[i]+"円");
    showSupply(card);
    return card;
  }
  function more(){
    const start=shown,frag=document.createDocumentFragment();
    for(const e of matches.slice(start,start+pageSize)){frag.append(entry(e));shown++;}
    results.append(frag);
    byId("more").hidden=shown>=matches.length;
    byId("more").textContent="さらに"+Math.min(pageSize,matches.length-shown)+"品目を見る";
    if(start>0 && results.children[start]){
      const next=results.children[start].querySelector("h3");
      next.tabIndex=-1;next.focus();
    }
  }
  function draw(items,note=""){
    matches=items;shown=0;
    results.replaceChildren();
    byId("count").textContent=num(matches.length)+"品目"+(matches.length!==entries.length?" ／ 全"+num(entries.length)+"品目":"");
    byId("notice").hidden=!note;
    byId("notice").textContent=note;
    more();
  }

  async function janRecord(jan){
    check(/^(45|49)\d{11}$/.test(jan) &&
      Array.from(jan).reduce((s,c,i)=>s+Number(c)*(i%2?3:1),0)%10===0);
    const manifest=JSON.parse(await read("../barcode-index/manifest.json"));
    const key=jan.slice(-3,-1);
    check([1,2].includes(manifest.schema));
    const file=manifest.shards[key];
    check(typeof file==="string" && /^\d{2}-[0-9a-f]{64}\.json$/.test(file) && file.startsWith(key+"-"));
    const map=JSON.parse(await read("../barcode-index/"+file,file.slice(3,-5)));
    const rec=map[jan];
    if(!rec) return null;
    const med=supply.items.get(rec.yj);
    check(med && rec.package && typeof rec.package==="string" &&
      ["maker","seller","name","spec"].every(k=>nf(med[k])===rec[k]));
    return rec;
  }
  const unknown="一致する掲載品目が見つかりません。品名や規格を短くして再検索するか、厚労省の原表でご確認ください。";
  function searchTerm(term,fields){
    // Keep decimal boundaries intact: 5mg must not match 25mg or 0.5mg.
    if(!/^\d/.test(term)) return fields.some(s=>s.includes(term));
    return fields.some(s=>{
      let from=0;
      while(from<s.length){
        const pos=s.indexOf(term,from);
        if(pos<0) break;
        if(!pos || !/[\d.]/.test(s[pos-1])) return true;
        from=pos+1;
      }
      return false;
    });
  }
  async function search(){
    const id=++sequence;
    byId("clear").hidden=!query.value;
    if(!entries || composing) return;
    const value=nf(query.value), code=value.toUpperCase();
    if(exactYj && value===exactYj){
      const found=entries.filter(x=>x.row[1]===exactYj);
      draw(found,found.length?"":unknown);return;
    }
    if(/^\d{13}$/.test(value)){
      if(!supply){
        draw([],supplyFailed?"供給データを取得できず、JANの照合は未確認です。品名かYJコードでお調べください。":"JANを照合しています。");
        byId("count").textContent="";return;
      }
      draw([],"JANを照合しています。");byId("count").textContent="";
      try{
        const rec=await janRecord(value);
        if(id!==sequence) return;
        const found=rec?entries.filter(e=>e.row[1]===rec.yj):[];
        draw(found,found.length?"JAN一致　"+rec.package+" ／ 制度の照合は品目単位です。":"掲載品目とのJAN照合ができません。販売名またはYJコードと原表でご確認ください。");
      }catch{
        if(id===sequence){draw([],"JANを照合できません。13桁の番号を確認し、品名かYJコードでもお試しください。");byId("count").textContent="";}
      }
      return;
    }
    if(/^(?:\(01\)|\d{14,})/.test(value)){
      draw([],"GS1コードからは判定できません。販売包装のJAN（13桁）か、品名で検索してください。");byId("count").textContent="";return;
    }
    const terms=value.split(/\s+/).map(norm).filter(Boolean);
    const filtered=entries.filter(({row,terms:fields})=>terms.every(t=>{
      const token=t.toUpperCase();
      if(/^\d{7}(?:[A-Z]\d{0,4})?$/.test(token)) return row[0].startsWith(token)||row[1].startsWith(token);
      return searchTerm(t,fields);
    }));
    const shared=shape.test(code)&&filtered.some(e=>e.row[0]===code && e.row[1]!==code);
    draw(filtered,!filtered.length?unknown:shared?"薬価コードの一致を含みます。品目ごとのYJコードをご確認ください。":"");
  }
  function fromHash(){
    const yj=new URLSearchParams(location.hash.slice(1)).get("yj");
    exactYj=yj && shape.test(yj)?yj:"";
    query.value=exactYj;
    search();
  }
  function typed(){
    if(exactYj){exactYj="";history.replaceState(null,"",location.pathname);}
    search();
  }
  window.addEventListener("hashchange",fromHash);
  query.addEventListener("compositionstart",()=>{composing=true;sequence++;});
  query.addEventListener("compositionend",()=>{composing=false;typed();});
  query.addEventListener("input",e=>{if(!composing && !e.isComposing) typed();});
  byId("search").addEventListener("submit",e=>{e.preventDefault();if(!composing) search();});
  byId("clear").addEventListener("click",()=>{query.value="";typed();query.focus();});
  document.querySelectorAll("[data-query]").forEach(b=>b.addEventListener("click",()=>{
    query.value=b.dataset.query;typed();query.focus();
  }));
  document.querySelector(".return").addEventListener("click",e=>{
    e.preventDefault();
    query.focus({preventScroll:true});
    query.scrollIntoView({block:"center"});
  });
  byId("more").addEventListener("click",more);
  byId("retry").addEventListener("click",()=>location.reload());
  fromHash();
  catalog().then(list=>{
    entries=list;search();renderSupply();
    return loadSupply().then(v=>{supply=v;}).catch(()=>{
      supplyFailed=true;byId("retry").hidden=false;
    }).finally(()=>{
      renderSupply();
      if(!composing && /^\d{13}$/.test(nf(query.value))) search();
    });
  }).catch(()=>{
    results.replaceChildren();
    byId("count").textContent="";
    byId("more").hidden=true;
    byId("status").textContent="対象医薬品リストを取得・確認できません。厚労省の原表をご確認ください。";
    byId("retry").hidden=false;
  });
})();
