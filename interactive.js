/* Office Class — interactive formula workbench, route builder, matching workshop.
   Answers are checked and stored by the server, not by this script. */
(function(){
"use strict";
var root=null,course=0,missions=[],answers={},stage=0,feedback=null,selectedLeft=null,
    busy=false,previouslySaved=null,touched={};
function el(tag,props){var node=document.createElement(tag);if(props)Object.keys(props).forEach(function(k){if(k==="class")node.className=props[k];else if(k==="text")node.textContent=props[k];else node.setAttribute(k,props[k]);});return node}
function escapeHTML(s){return String(s==null?"":s).replace(/[&<>"']/g,function(x){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[x]})}
function link(text,url){return '<a href="'+url+'">'+escapeHTML(text)+'</a>'}
function resetAnswer(task){
 if(task.mode==="formula")return [];
 if(task.mode==="sequence")return task.steps.map(function(x){return x.id});
 if(task.mode==="pairs")return task.left.map(function(){return null});
 return "";
}
function answered(task){
 var a=answers[task.id];
 if(task.mode==="formula")return a.length===task.pieces.length;
 if(task.mode==="pairs")return a.every(function(x){return x!==null});
 if(task.mode==="sequence")return Boolean(touched[task.id]);
 if(task.mode==="number")return String(a).trim()!=="";
 return true;
}
function resetAll(){answers={};touched={};missions.forEach(function(task){answers[task.id]=resetAnswer(task)});stage=0;feedback=null;selectedLeft=null;busy=false}
function status(text,type){var n=root&&root.querySelector("#trainerStatus");if(n){n.textContent=text;n.className="trainer-status "+(type||"")}}
function heading(task){
 var count=missions.length,complete=missions.filter(answered).length;
 return '<div class="trainer-top"><div class="trainer-eyebrow">ИНТЕРАКТИВНАЯ ПРАКТИКА · ТЕМА '+String(course).padStart(2,"0")+'</div>'+
 '<h2>Тренажёр Calc</h2><p>Собирай формулы, выстраивай алгоритмы, сопоставляй определения. Ответы проверяются сервером.</p>'+
 '<div class="trainer-meter"><span style="width:'+(100*complete/count)+'%"></span></div>'+
 '<div class="trainer-stepdots">'+missions.map(function(m,i){return '<button type="button" class="trainer-stepdot '+(i===stage?'is-current ':'')+(answered(m)?'is-done':'')+'" data-station="'+i+'" title="Задание '+(i+1)+'">'+(i+1)+'</button>'}).join("")+'</div></div>'+
 '<div class="trainer-stage-head"><span class="trainer-chip">'+escapeHTML(task.help)+'</span><span class="trainer-count">'+(stage+1)+' из '+count+'</span></div>'+
 '<h3>'+escapeHTML(task.title)+'</h3><p class="trainer-hint">'+escapeHTML(task.hint)+'</p>';
}
function formulaBody(task){
 var picked=answers[task.id],lookup={};
 task.pieces.forEach(function(x){lookup[x.id]=x.text});
 var expression=picked.map(function(id){return '<button type="button" data-undo-to="'+id+'" class="formula-piece placed" title="Убрать фрагмент">'+escapeHTML(lookup[id])+'</button>'}).join("");
 var remaining=task.pieces.filter(function(x){return picked.indexOf(x.id)===-1});
 return '<div class="formula-workbench"><div class="formula-expression" role="group" aria-label="Составленная формула">'+
 (expression||'<span class="formula-placeholder">Нажимай на блоки ниже ↓</span>')+'</div>'+
 '<div class="formula-bank">'+remaining.map(function(p){return '<button type="button" class="formula-piece" data-piece="'+p.id+'">'+escapeHTML(p.text)+'</button>'}).join("")+'</div>'+
 '<div class="formula-actions"><button type="button" class="trainer-minor" data-undo="true">↶ Отменить</button>'+
 '<button type="button" class="trainer-minor" data-clear="true">Очистить</button></div></div>';
}
function sequenceBody(task){
 var ids=answers[task.id],map={};task.steps.forEach(function(x){map[x.id]=x.text});
 return '<div class="sequence-note">Переставляй карточки вверх и вниз или перетаскивай мышью:</div><div class="sequence-list">'+
 ids.map(function(id,index){return '<div class="sequence-item" draggable="true" data-drag="'+index+'">'+
 '<span class="sequence-index">'+(index+1)+'</span><span class="sequence-text">'+escapeHTML(map[id])+'</span>'+
 '<div class="sequence-actions"><button type="button" data-move="'+index+':-1" '+(index===0?'disabled':'')+' aria-label="Выше">↑</button>'+
 '<button type="button" data-move="'+index+':1" '+(index===ids.length-1?'disabled':'')+' aria-label="Ниже">↓</button></div></div>'}).join("")+'</div>';
}
function pairsBody(task){
 var state=answers[task.id],left=task.left,right=task.right;
 return '<div class="pairs-instructions">Нажми понятие слева, затем его определение справа. Для изменения связи выбери понятие снова.</div>'+
 '<div class="pairs-grid"><div class="pairs-column"><div class="pairs-column-head">ПОНЯТИЕ</div>'+
 left.map(function(x,i){var link=state[i],active=selectedLeft===i;return '<button type="button" data-left="'+i+'" class="match-option '+(active?'active ':'')+(link!==null?'linked':'')+'">'+
 '<span class="match-index">'+(i+1)+'</span>'+escapeHTML(x.text)+'<span class="match-mark">'+(link!==null?'✓':'')+'</span></button>'}).join("")+
 '</div><div class="pairs-column"><div class="pairs-column-head">ОПРЕДЕЛЕНИЕ</div>'+
 right.map(function(x){var attached=state.indexOf(x.id)!==-1;return '<button type="button" data-right="'+x.id+'" class="match-option '+(attached?'linked':'')+'">'+
 escapeHTML(x.text)+'<span class="match-mark">'+(attached?'✓':'')+'</span></button>'}).join("")+'</div></div>'+
 '<button type="button" data-pairs-reset="true" class="trainer-minor">Сбросить связи</button>';
}
function numberBody(task){
 return '<div class="trainer-number"><span>Ответ</span><input id="trainerNumber" inputmode="decimal" autocomplete="off" type="text" placeholder="Например, 1685" value="'+escapeHTML(answers[task.id])+'">'+
 '<small>Запиши только число. Можно использовать десятичную запятую.</small></div>';
}
function body(task){
 if(task.mode==="formula")return formulaBody(task);
 if(task.mode==="sequence")return sequenceBody(task);
 if(task.mode==="pairs")return pairsBody(task);
 return numberBody(task);
}
function render(){
 if(!root)return;
 var task=missions[stage],last=stage===missions.length-1;
 root.innerHTML='<section class="trainer-shell">'+heading(task)+'<div class="trainer-workzone">'+body(task)+'</div>'+
 '<div class="trainer-actions"><button type="button" data-prev="true" class="trainer-back" '+(stage===0?'disabled':'')+'>← К предыдущему</button>'+
 '<button type="button" data-next="true" class="trainer-next">'+(last?'Проверить и сохранить ✓':'Следующее задание →')+'</button></div>'+
 '<div id="trainerStatus" class="trainer-status" role="status" aria-live="polite"></div></section>';
 if(feedback)showFeedback(feedback);
 bindEvents();
}
function correctResponse(task,result){
 if(result.correct)return "";
 var sol=result.solution;
 if(task.mode==="number")return '<div class="trainer-right-answer">Правильное число: <b>'+escapeHTML(sol)+'</b></div>';
 if(task.mode==="formula"){
  var pieces={};task.pieces.forEach(function(x){pieces[x.id]=x.text});
  return '<div class="trainer-right-answer">Правильная формула: <code>'+escapeHTML(sol.map(function(id){return pieces[id]}).join(""))+'</code></div>';
 }
 if(task.mode==="sequence"){
  var map={};task.steps.forEach(function(x){map[x.id]=x.text});
  return '<div class="trainer-right-answer">Верный порядок: '+escapeHTML(sol.map(function(id,i){return (i+1)+". "+map[id]}).join(" → "))+'</div>';
 }
 if(task.mode==="pairs"){
  var left={};task.left.forEach(function(x){left[x.id]=x.text});
  var right={};task.right.forEach(function(x){right[x.id]=x.text});
  return '<div class="trainer-right-answer">'+sol.map(function(id,i){return escapeHTML(left[i])+" — "+escapeHTML(right[id])}).join("<br>")+'</div>';
 }
 return "";
}
function showFeedback(outcome){
 var area=document.createElement("section");area.className="trainer-result";
 var max=outcome.total,correct=outcome.score,pct=outcome.percent;
 area.innerHTML='<div class="trainer-result-burst">✦</div><h3>'+ (pct===100?'Все задания выполнены!':'Тренажёр пройден')+'</h3>'+
 '<div class="trainer-score">'+correct+' <span>/ '+max+'</span></div>'+
 '<p>'+pct+'% правильных решений '+(outcome.saved?'· результат сохранён в твоём аккаунте':'')+'</p>'+
 '<div class="trainer-feedback-list">'+outcome.results.map(function(r,i){return '<div class="trainer-feedback-item '+(r.correct?'correct':'incorrect')+'"><strong>'+
 (r.correct?'✓':'↻')+' '+escapeHTML(missions[i].help)+'</strong><span>'+escapeHTML(r.explanation)+'</span>'+correctResponse(missions[i],r)+'</div>'}).join("")+'</div>'+
 '<div class="trainer-result-actions"><button type="button" class="trainer-next" data-retry="true">Пройти ещё раз</button> '+
 '<a class="trainer-account-link" href="account.html">Мой прогресс →</a></div>';
 root.querySelector(".trainer-shell").replaceWith(area);
 area.querySelector("[data-retry]").onclick=function(){resetAll();render()};
}
function moveSequence(index,delta){
 var task=missions[stage],arr=answers[task.id],dest=index+delta;
 if(dest<0||dest>=arr.length)return;
 var removed=arr.splice(index,1)[0];arr.splice(dest,0,removed);touched[task.id]=true;render();
}
function bindEvents(){
 root.onclick=function(e){
  var b=e.target.closest("button");if(!b||busy)return;
  var task=missions[stage];
  if(b.hasAttribute("data-station")){stage=Number(b.dataset.station);selectedLeft=null;render();return}
  if(b.hasAttribute("data-piece")){answers[task.id].push(Number(b.dataset.piece));render();return}
  if(b.hasAttribute("data-undo-to")){var selected=Number(b.dataset.undoTo),idx=answers[task.id].indexOf(selected);if(idx>=0)answers[task.id].splice(idx,1);render();return}
  if(b.hasAttribute("data-undo")){answers[task.id].pop();render();return}
  if(b.hasAttribute("data-clear")){answers[task.id]=[];render();return}
  if(b.hasAttribute("data-move")){var p=b.dataset.move.split(":");moveSequence(Number(p[0]),Number(p[1]));return}
  if(b.hasAttribute("data-left")){selectedLeft=Number(b.dataset.left);render();return}
  if(b.hasAttribute("data-right")){if(selectedLeft===null){status("Сначала выбери понятие слева.","error");return}
   var right=Number(b.dataset.right),state=answers[task.id],existing=state.indexOf(right);
   if(existing!==-1)state[existing]=null;state[selectedLeft]=right;selectedLeft=null;render();return}
  if(b.hasAttribute("data-pairs-reset")){answers[task.id]=resetAnswer(task);selectedLeft=null;render();return}
  if(b.hasAttribute("data-prev")){stage=Math.max(0,stage-1);selectedLeft=null;render();return}
  if(b.hasAttribute("data-next")){
   if(!answered(task)){status("Заверши задание, прежде чем продолжать.","error");return}
   if(stage<missions.length-1){stage++;selectedLeft=null;render();return}
   var undone=missions.filter(function(t){return !answered(t)});
   if(undone.length){status("Есть незавершённые задания. Проверь все станции.","error");return}
   submit();return;
  }
 };
 var input=root.querySelector("#trainerNumber");
 if(input)input.oninput=function(){answers[missions[stage].id]=input.value};
 var dragged=null;
 root.ondragstart=function(e){var item=e.target.closest("[data-drag]");if(!item)return;
  dragged=Number(item.dataset.drag);e.dataTransfer.effectAllowed="move";
  try{e.dataTransfer.setData("text/plain",String(dragged))}catch(err){}
 };
 root.ondragover=function(e){if(dragged!==null&&e.target.closest("[data-drag]")){e.preventDefault();e.dataTransfer.dropEffect="move"}};
 root.ondrop=function(e){var item=e.target.closest("[data-drag]");if(dragged===null||!item)return;
  e.preventDefault();var dest=Number(item.dataset.drag);
  if(dest!==dragged)moveSequence(dragged,dest-dragged);
  dragged=null;
 };
 root.ondragend=function(){dragged=null};
}
async function submit(){
 var area=root.querySelector("#trainerStatus");
 busy=true;if(area)area.textContent="Проверяем решения и сохраняем результат…";
 try{
  var current=await fetch("api/auth/me",{credentials:"same-origin",cache:"no-store"});
  if(!current.ok)throw Error("Для сохранения прогресса нужно войти в аккаунт ученика.");
  var session=await current.json();
  if(session.user.role!=="student")throw Error("Результаты сохраняются только в аккаунте ученика.");
  if(session.user.must_change_password)throw Error("Сначала измени временный пароль в личном кабинете.");
  var req=await fetch("api/exercises/"+course+"/submit",{
   method:"POST",credentials:"same-origin",
   headers:{"Content-Type":"application/json","X-CSRF-Token":session.csrf_token},
   body:JSON.stringify({answers:answers})
  });
  var data=await req.json();if(!req.ok)throw Error(data.error||"Ошибка проверки.");
  feedback=data;showFeedback(data);
 }catch(e){status(e.message+" "+(e.message.includes("войти")?"Открой вкладку «Войти».":""),"error")}
 finally{busy=false}
}
function loading(){if(root)root.innerHTML='<div class="trainer-loading">▦ Загружаем интерактивные задания…</div>'}
async function renderCourse(target,lessonId){
 root=target;course=Number(lessonId);missions=[];answers={};touched={};feedback=null;loading();
 try{
  var response=await fetch("api/exercises/"+course,{cache:"no-store"});
  if(!response.ok)throw Error("Для интерактивного тренажёра запусти серверную версию сайта.");
  var payload=await response.json();missions=payload.missions||[];
  if(!missions.length)throw Error("Для этой темы ещё нет заданий.");
  resetAll();render();
 }catch(e){if(root===target)target.innerHTML='<section class="panel trainer-unavailable"><h2>Практический тренажёр</h2><p>'+escapeHTML(e.message)+'</p><p>Сервер запускается вместе с сайтом, например командой <code>python3 start_demo.py</code>.</p></section>'}
}
window.OfficeTrainer={render:renderCourse};
})();
