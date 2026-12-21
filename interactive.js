/* Office Class — проверка каждого задания один раз с сохранением на сервере. */
(function(){
"use strict";
var root=null,course=0,missions=[],checked={},answers={},touched={},stage=0,selectedLeft=null,busy=false,loadId=0;
function escapeHTML(s){return String(s==null?"":s).replace(/[&<>"']/g,function(x){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[x]})}
function empty(task){
 if(task.mode==="formula")return [];
 if(task.mode==="sequence")return task.steps.map(function(x){return x.id});
 if(task.mode==="pairs")return task.left.map(function(){return null});
 return "";
}
function filled(task){
 var a=answers[task.id];
 if(task.mode==="formula")return a.length===task.pieces.length;
 if(task.mode==="sequence")return !!touched[task.id];
 if(task.mode==="pairs")return a.every(function(v){return v!==null});
 return String(a).trim().length>0;
}
function solutionMarkup(task,result){
 if(result.correct)return "";
 var solution=result.solution;
 if(task.mode==="formula"){
  var tokens={};task.pieces.forEach(function(piece){tokens[piece.id]=piece.text});
  return '<div class="trainer-right-answer">Правильная формула: <code>'+escapeHTML(solution.map(function(i){return tokens[i]}).join(""))+'</code></div>'
 }
 if(task.mode==="sequence"){
  var map={};task.steps.forEach(function(x){map[x.id]=x.text});
  return '<div class="trainer-right-answer">Порядок действий: '+escapeHTML(solution.map(function(i){return map[i]}).join(" → "))+'</div>'
 }
 if(task.mode==="pairs"){
  var left={},right={};task.left.forEach(function(x){left[x.id]=x.text});task.right.forEach(function(x){right[x.id]=x.text});
  return '<div class="trainer-right-answer">'+solution.map(function(id,i){return escapeHTML(left[i])+" — "+escapeHTML(right[id])}).join("<br>")+'</div>'
 }
 return '<div class="trainer-right-answer">Правильный ответ: <strong>'+escapeHTML(solution)+'</strong></div>'
}
function heading(task){
 var done=missions.filter(function(t){return !!checked[t.id]}).length;
 return '<div class="trainer-top"><div class="trainer-eyebrow">ПРОВЕРКА ЗНАНИЙ · ТЕМА '+String(course).padStart(2,"0")+'</div>'+
 '<h2>Интерактивный тренажёр</h2><p>Каждое задание проверяется отдельно. После проверки ответ изменить нельзя.</p>'+
 '<div class="trainer-meter"><span style="width:'+(100*done/missions.length)+'%"></span></div>'+
 '<div class="trainer-stepdots">'+missions.map(function(t,i){
  return '<button type="button" class="trainer-stepdot '+(i===stage?'is-current ':'')+(checked[t.id]?'is-done':'')+'" data-station="'+i+'" '+(!checked[t.id]&&i!==stage?'disabled':'')+' title="Задание '+(i+1)+'">'+(i+1)+'</button>';
 }).join("")+'</div></div>'+
 '<div class="trainer-stage-head"><span class="trainer-chip">'+escapeHTML(task.help)+'</span><span class="trainer-count">'+(stage+1)+' из '+missions.length+'</span></div>'+
 '<h3>'+escapeHTML(task.title)+'</h3><p class="trainer-hint">'+escapeHTML(task.hint)+'</p>';
}
function formulaBody(task){
 var picked=answers[task.id],lookup={};task.pieces.forEach(function(x){lookup[x.id]=x.text});
 return '<div class="formula-workbench"><div class="formula-expression">'+
 (picked.length?picked.map(function(id){return '<button type="button" class="formula-piece placed" data-remove="'+id+'" title="Убрать">'+escapeHTML(lookup[id])+'</button>'}).join(""):'<span class="formula-placeholder">Нажимай на блоки ниже ↓</span>')+'</div>'+
 '<div class="formula-bank">'+task.pieces.filter(function(x){return picked.indexOf(x.id)===-1}).map(function(x){
  return '<button type="button" class="formula-piece" data-piece="'+x.id+'">'+escapeHTML(x.text)+'</button>'
 }).join("")+'</div><div class="formula-actions"><button type="button" data-undo class="trainer-minor">↶ Отменить</button><button type="button" data-clear class="trainer-minor">Очистить</button></div></div>';
}
function sequenceBody(task){
 var map={};task.steps.forEach(function(x){map[x.id]=x.text});
 return '<div class="sequence-note">Расставь шаги в правильном порядке. Перетаскивай карточки или используй стрелки.</div><div class="sequence-list">'+
 answers[task.id].map(function(id,i){return '<div class="sequence-item" draggable="true" data-drag="'+i+'"><span class="sequence-index">'+(i+1)+'</span>'+
 '<span class="sequence-text">'+escapeHTML(map[id])+'</span><div class="sequence-actions">'+
 '<button type="button" data-move="'+i+':-1" '+(i===0?'disabled':'')+' aria-label="Выше">↑</button>'+
 '<button type="button" data-move="'+i+':1" '+(i===task.steps.length-1?'disabled':'')+' aria-label="Ниже">↓</button></div></div>'
 }).join("")+'</div>';
}
function pairsBody(task){
 var values=answers[task.id];
 return '<div class="pairs-instructions">Нажми понятие слева, затем его определение справа.</div><div class="pairs-grid">'+
 '<div class="pairs-column"><div class="pairs-column-head">ПОНЯТИЕ</div>'+task.left.map(function(x,i){
  return '<button type="button" data-left="'+i+'" class="match-option '+(i===selectedLeft?'active ':'')+(values[i]!==null?'linked':'')+'">'+
  '<span class="match-index">'+(i+1)+'</span>'+escapeHTML(x.text)+'</button>'
 }).join("")+'</div><div class="pairs-column"><div class="pairs-column-head">ОПРЕДЕЛЕНИЕ</div>'+task.right.map(function(x){
  return '<button type="button" data-right="'+x.id+'" class="match-option '+(values.indexOf(x.id)!==-1?'linked':'')+'">'+escapeHTML(x.text)+'</button>'
 }).join("")+'</div></div><button type="button" data-reset-pairs class="trainer-minor">Очистить связи</button>';
}
function entry(task){
 if(task.mode==="formula")return formulaBody(task);
 if(task.mode==="sequence")return sequenceBody(task);
 if(task.mode==="pairs")return pairsBody(task);
 return '<div class="trainer-number"><span>Ответ</span><input id="trainerNumber" inputmode="decimal" autocomplete="off" type="text" value="'+escapeHTML(answers[task.id])+'" placeholder="Введи число"></div>';
}
function resultPanel(task,r){
 return '<div class="mission-checked '+(r.correct?'is-correct':'is-wrong')+'">'+
 '<div class="mission-result-heading">'+(r.correct?'✓ Верно!':'✕ Есть ошибка')+'</div>'+
 '<p>'+escapeHTML(r.explanation)+'</p>'+
 solutionMarkup(task,r)+
 '<div class="mission-locked">Ответ проверен и сохранён. Изменить его нельзя.</div></div>';
}
function renderSummary(){
 var correct=missions.filter(function(m){return checked[m.id]&&checked[m.id].correct}).length,all=missions.length;
 root.innerHTML='<section class="trainer-result"><div class="trainer-result-burst">✦</div><h3>Тренажёр завершён</h3>'+
 '<div class="trainer-score">'+correct+' <span>/ '+all+'</span></div><p>'+Math.round(100*correct/all)+'% правильных ответов. Результат сохранён в личном кабинете.</p>'+
 '<div class="trainer-feedback-list">'+missions.map(function(t,i){var r=checked[t.id];return '<div class="trainer-feedback-item '+(r.correct?'correct':'incorrect')+'"><strong>'+
 (r.correct?'✓':'✕')+' '+escapeHTML(t.help)+'</strong><span>'+escapeHTML(r.explanation)+'</span>'+solutionMarkup(t,r)+'</div>'
 }).join("")+'</div><a class="trainer-account-link" href="account.html">Мой прогресс →</a></section>';
}
function render(){
 if(!root||!missions.length)return;
 if(stage>=missions.length){renderSummary();return}
 var task=missions[stage],result=checked[task.id],last=stage===missions.length-1;
 root.innerHTML='<section class="trainer-shell">'+heading(task)+
 (result?resultPanel(task,result):'<div class="trainer-workzone">'+entry(task)+'</div>')+
 '<div class="trainer-actions">'+
 (stage>0?'<button type="button" class="trainer-back" data-prev>← Предыдущее</button>':'<span></span>')+
 (result?'<button type="button" class="trainer-next" data-next>'+(last?'Итоги →':'Следующее задание →')+'</button>':
 '<button type="button" class="trainer-next" data-check>Проверить ответ ✓</button>')+
 '</div><div id="trainerStatus" class="trainer-status" role="status" aria-live="polite"></div></section>';
 bind();
}
function message(text){var status=root.querySelector("#trainerStatus");if(status)status.textContent=text}
function move(index,d){
 var t=missions[stage],items=answers[t.id],other=index+d;
 if(other<0||other>=items.length)return;
 var value=items.splice(index,1)[0];items.splice(other,0,value);touched[t.id]=true;render();
}
function bind(){
 root.onclick=function(e){
  var button=e.target.closest("button");if(!button||busy)return;
  var task=missions[stage],state=answers[task.id],locked=!!checked[task.id];
  if(button.hasAttribute("data-station")){
   var destination=Number(button.dataset.station);
   if(destination===stage||!checked[missions[destination].id])return;
   stage=destination;selectedLeft=null;render();return;
  }
  if(button.hasAttribute("data-prev")){stage=Math.max(0,stage-1);render();return}
  if(button.hasAttribute("data-next")){
   if(!locked)return;
   stage++;render();return;
  }
  if(locked)return;
  if(button.hasAttribute("data-piece")){state.push(Number(button.dataset.piece));render();return}
  if(button.hasAttribute("data-remove")){state.splice(state.indexOf(Number(button.dataset.remove)),1);render();return}
  if(button.hasAttribute("data-undo")){state.pop();render();return}
  if(button.hasAttribute("data-clear")){answers[task.id]=[];render();return}
  if(button.hasAttribute("data-move")){var parts=button.dataset.move.split(":");move(Number(parts[0]),Number(parts[1]));return}
  if(button.hasAttribute("data-left")){selectedLeft=Number(button.dataset.left);render();return}
  if(button.hasAttribute("data-right")){
   if(selectedLeft===null){message("Выбери сначала понятие слева.");return}
   var right=Number(button.dataset.right),previous=state.indexOf(right);
   if(previous>=0)state[previous]=null;
   state[selectedLeft]=right;selectedLeft=null;render();return;
  }
  if(button.hasAttribute("data-reset-pairs")){answers[task.id]=empty(task);render();return}
  if(button.hasAttribute("data-check")){
   if(!filled(task)){message("Сначала выполни задание.");return}
   checkOne(task);return;
  }
 };
 var input=root.querySelector("#trainerNumber");
 if(input)input.oninput=function(){answers[missions[stage].id]=input.value};
 var dragged=null;
 root.ondragstart=function(e){var item=e.target.closest("[data-drag]");if(!item||checked[missions[stage].id])return;
  dragged=Number(item.dataset.drag);e.dataTransfer.effectAllowed="move";
  try{e.dataTransfer.setData("text/plain",String(dragged))}catch(err){}
 };
 root.ondragover=function(e){if(dragged!==null&&e.target.closest("[data-drag]")){e.preventDefault();e.dataTransfer.dropEffect="move"}};
 root.ondrop=function(e){var item=e.target.closest("[data-drag]");if(dragged===null||!item)return;
  e.preventDefault();var pos=Number(item.dataset.drag);if(pos!==dragged)move(dragged,pos-dragged);dragged=null;
 };
 root.ondragend=function(){dragged=null};
}
async function checkOne(task){
 busy=true;var button=root.querySelector("[data-check]");
 if(button)button.disabled=true;
 message("Проверяем ответ и сохраняем результат…");
 try{
  var auth=await fetch("api/auth/me",{credentials:"same-origin",cache:"no-store"});
  if(!auth.ok)throw Error("Войди в аккаунт ученика.");
  var session=await auth.json();
  if(session.user.role!=="student")throw Error("Для тренажёра нужен аккаунт ученика.");
  if(session.user.must_change_password)throw Error("Сначала измени временный пароль в личном кабинете.");
  var response=await fetch("api/exercises/"+course+"/check",{
   method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-CSRF-Token":session.csrf_token},
   body:JSON.stringify({mission_id:task.id,answer:answers[task.id]})
  });
  var data=await response.json();
  if(!response.ok)throw Error(data.error||"Не удалось сохранить ответ.");
  checked[task.id]=data;render();
 }catch(err){
  if(button)button.disabled=false;
  message(err.message);
 }finally{busy=false}
}
async function renderCourse(target,lessonId){
 var ticket=++loadId;root=target;course=Number(lessonId);missions=[];answers={};checked={};touched={};stage=0;selectedLeft=null;
 target.innerHTML='<div class="trainer-loading">Загружаем задания…</div>';
 try{
  var auth=await fetch("api/auth/me",{credentials:"same-origin",cache:"no-store"});
  if(!auth.ok)throw Error("Войди в аккаунт ученика, чтобы пройти тренажёр.");
  var session=await auth.json();
  if(session.user.role!=="student")throw Error("Тренажёр доступен ученикам. Для проверки создай учебный аккаунт.");
  if(session.user.must_change_password)throw Error("Сначала измени временный пароль в личном кабинете.");
  var response=await fetch("api/exercises/"+course,{credentials:"same-origin",cache:"no-store"});
  if(!response.ok)throw Error("Тренажёр временно недоступен.");
  var data=await response.json();
  if(ticket!==loadId||root!==target)return;
  missions=data.missions||[];checked=data.checked||{};
  if(!missions.length)throw Error("Задания этой темы отсутствуют.");
  missions.forEach(function(task){answers[task.id]=empty(task)});
  var first=missions.findIndex(function(task){return !checked[task.id]});
  stage=first===-1?missions.length:first;render();
 }catch(err){
  if(ticket!==loadId||root!==target)return;
  var action=err.message.includes("Войди")?'<a class="button primary" href="login.html">Войти</a>':
             err.message.includes("пароль")?'<a class="button primary" href="account.html">Мой кабинет</a>':'';
  target.innerHTML='<section class="panel trainer-unavailable"><h2>Тренажёр</h2><p>'+escapeHTML(err.message)+'</p>'+action+'</section>';
 }
}
window.OfficeTrainer={render:renderCourse};
})();
