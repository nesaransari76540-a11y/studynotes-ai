let language="hi", currentNotes="", currentTitle="Study Notes";
const $=id=>document.getElementById(id);
document.querySelectorAll(".lang").forEach(b=>b.addEventListener("click",()=>{document.querySelectorAll(".lang").forEach(x=>x.classList.remove("active"));b.classList.add("active");language=b.dataset.lang;}));
async function refreshUsage(){try{const r=await fetch("/api/usage");const d=await r.json();$("usage").textContent=`${d.used} / ${d.limit}`;}catch{$("usage").textContent="— / 10";}}
$("generate").addEventListener("click",async()=>{
 const url=$("videoUrl").value.trim(); if(!url){$("status").textContent="Pehle YouTube video link paste karein.";return;}
 $("generate").disabled=true;$("generate").textContent="Generating notes… please wait";$("status").className="status";$("status").textContent="Video captions read ho rahe hain aur notes taiyaar ho rahe hain.";
 $("result").classList.add("hidden");
 try{const r=await fetch("/api/generate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({url,language})});const d=await r.json();if(!r.ok)throw new Error(d.error||"Something went wrong");
 currentNotes=d.notes;currentTitle=d.title;$("notes").textContent=d.notes;$("result").classList.remove("hidden");$("status").className="status ok";$("status").textContent="Notes successfully generated!";$("usage").textContent=`${d.used} / ${d.limit}`;$("result").scrollIntoView({behavior:"smooth"});
 }catch(e){$("status").textContent=e.message;}finally{$("generate").disabled=false;$("generate").innerHTML='Generate my notes <span>→</span>';await refreshUsage();}
});
$("download").addEventListener("click",async()=>{if(!currentNotes)return;const r=await fetch("/api/pdf",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({title:currentTitle,notes:currentNotes})});if(!r.ok){alert("PDF could not be created.");return;}const blob=await r.blob(),a=document.createElement("a"),u=URL.createObjectURL(blob);a.href=u;a.download="StudyNotes.pdf";a.click();URL.revokeObjectURL(u);});
function getSaved(){try{return JSON.parse(localStorage.getItem("studyNotesSaved")||"[]")}catch{return[]}}
function renderSaved(){const list=getSaved();$("savedList").innerHTML="";if(!list.length){$("savedList").textContent="Your saved notes will appear here.";return;}list.forEach((n,i)=>{const row=document.createElement("div");row.className="saveditem";const title=document.createElement("strong");title.textContent=n.title;const open=document.createElement("button");open.textContent="Open";open.onclick=()=>{currentNotes=n.notes;currentTitle=n.title;$("notes").textContent=n.notes;$("result").classList.remove("hidden");$("result").scrollIntoView({behavior:"smooth"});};const del=document.createElement("button");del.textContent="Delete";del.onclick=()=>{const a=getSaved();a.splice(i,1);localStorage.setItem("studyNotesSaved",JSON.stringify(a));renderSaved();};const actions=document.createElement("span");actions.append(open,del);row.append(title,actions);$("savedList").append(row);});}
$("save").addEventListener("click",()=>{if(!currentNotes)return;const a=getSaved();a.unshift({title:currentTitle,notes:currentNotes});localStorage.setItem("studyNotesSaved",JSON.stringify(a.slice(0,30)));renderSaved();$("save").textContent="✓ Saved";});
refreshUsage();renderSaved();
