(() => {
 let bubble=null;
 const selected=()=>((window.getSelection()?.toString())||"").trim();
 const remove=()=>{if(bubble){bubble.remove();bubble=null;}};
 document.addEventListener("mouseup",e=>{
  if(e.target?.closest?.("#mske-sentiment-bubble"))return;
  const text=selected();remove();if(!text||text.length<2||text.length>20000)return;
  bubble=document.createElement("button");bubble.id="mske-sentiment-bubble";bubble.textContent="Analyze sentiment";bubble.type="button";
  bubble.style.left=Math.min(e.clientX+scrollX,scrollX+innerWidth-175)+"px";bubble.style.top=e.clientY+scrollY+12+"px";
  bubble.addEventListener("mousedown",ev=>ev.preventDefault());
  bubble.addEventListener("click",async ev=>{ev.preventDefault();ev.stopPropagation();const chosen=selected()||text;chrome.storage.local.set({selectedText:chosen,sourceUrl:location.href});bubble.textContent="Saved — open extension icon";setTimeout(remove,2000);});
  document.documentElement.appendChild(bubble);
 });
 document.addEventListener("keydown",e=>{if(e.key==="Escape")remove();});
 document.addEventListener("mousedown",e=>{if(bubble&&!e.target.closest?.("#mske-sentiment-bubble"))remove();});
})();
