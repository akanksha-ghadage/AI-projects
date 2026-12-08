window.readXlsx = async function(url){
  const u=new Uint8Array(await (await fetch(url)).arrayBuffer());
  const dv=new DataView(u.buffer);
  let e=u.length-22; while(dv.getUint32(e,true)!==0x06054b50) e--;
  const n=dv.getUint16(e+10,true); let p=dv.getUint32(e+16,true); const files={};
  for(let i=0;i<n;i++){
    const m=dv.getUint16(p+10,true), cs=dv.getUint32(p+20,true), fl=dv.getUint16(p+28,true), xl=dv.getUint16(p+30,true), cl=dv.getUint16(p+32,true), lo=dv.getUint32(p+42,true);
    const name=new TextDecoder().decode(u.slice(p+46,p+46+fl));
    const lfl=dv.getUint16(lo+26,true), lxl=dv.getUint16(lo+28,true);
    const data=u.slice(lo+30+lfl+lxl, lo+30+lfl+lxl+cs);
    files[name]={m,data}; p+=46+fl+xl+cl;
  }
  async function txt(name){const f=files[name]; if(!f) return null; if(f.m===0) return new TextDecoder().decode(f.data);
    const s=new Blob([f.data]).stream().pipeThrough(new DecompressionStream('deflate-raw')); return await new Response(s).text();}
  const P=new DOMParser();
  const ss=[]; const sst=await txt('xl/sharedStrings.xml');
  if(sst){P.parseFromString(sst,'text/xml').querySelectorAll('si').forEach(si=>ss.push([...si.querySelectorAll('t')].map(t=>t.textContent).join('')));}
  const wb=P.parseFromString(await txt('xl/workbook.xml'),'text/xml');
  const rels=P.parseFromString(await txt('xl/_rels/workbook.xml.rels'),'text/xml');
  const rmap={}; rels.querySelectorAll('Relationship').forEach(r=>rmap[r.getAttribute('Id')]=r.getAttribute('Target'));
  const out={};
  for(const sh of wb.querySelectorAll('sheet')){
    const rid=sh.getAttribute('r:id')||sh.getAttributeNS('http://schemas.openxmlformats.org/officeDocument/2006/relationships','id');
    let t=rmap[rid]; t=t.startsWith('/')?t.slice(1):'xl/'+t;
    const doc=P.parseFromString(await txt(t),'text/xml'); const rows=[];
    doc.querySelectorAll('row').forEach(r=>{const row=[];r.querySelectorAll('c').forEach(c=>{const ref=c.getAttribute('r');const col=ref.replace(/\d+/g,'');let ci=0;for(const ch of col)ci=ci*26+ch.charCodeAt(0)-64;
      const v=c.querySelector('v'); let val=v?v.textContent:(c.querySelector('t')?c.querySelector('t').textContent:'');
      if(c.getAttribute('t')==='s') val=ss[+val]; row[ci-1]=(val||'').replace(/\s+/g,' ').trim();});
      rows.push(row.map(x=>x??'').join('|'));});
    out[sh.getAttribute('name')]=rows.filter(r=>r.replace(/\|/g,'').length);
  }
  return out;
};


// Usage: open any page on https://rbidocs.rbi.org.in in a browser, paste this file into the console,
// then run: await sibcLine('2026-10', 'SIBC30112026EN.xlsx')  (file names are in data/raw/manifest.csv).
// It prints one line in the format of data/raw/rbi_sibc/release_pairs.txt.
window.sibcLine = async function(month, file){
  const MON={Jan:1,Feb:2,Mar:3,Apr:4,May:5,Jun:6,Jul:7,Aug:8,Sep:9,Oct:10,Nov:11,Dec:12};
  const pd=s=>{const m=(s||'').match(/(\d{1,2})\.\s*([A-Za-z]{3})[a-z]*\.?,?\s*(\d{4})/);return m?m[3]+'-'+String(MON[m[2]]).padStart(2,'0')+'-'+m[1].padStart(2,'0'):null;};
  const code=l=>{let m=l.match(/^(I{1,3}\.|\d+(?:\.\d+)*\.)/); if(m) return m[1].replace(/\.$/,''); m=l.match(/^\((x|ix|iv|v?i{0,3})\)/); return m?'PS_'+m[1]:null;};
  const o=await readXlsx('/rdocs/content/docs/'+file); const rows=o[Object.keys(o)[0]];
  const march=month.endsWith('-03'); const [ya,cur]=march?[2,3]:[3,5];
  let ps=false; const hd=[], vals=[];
  for(const r of rows){const c=r.split('|');
    if(pd(c[ya])&&pd(c[cur])){hd.push(pd(c[ya])+'>'+pd(c[cur]));continue;}
    if(/^Priority Sector/i.test(c[0])) ps=true;
    const cd=code(c[0]); if(!cd||(!ps&&cd.startsWith('PS_'))) continue;
    vals.push(cd+'='+Math.round(parseFloat(c[ya]))+'/'+Math.round(parseFloat(c[cur])));}
  return [month, ...[...new Set(hd)], ...vals].join(' ');
};
