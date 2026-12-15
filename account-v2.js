/* Office Class — persisted student achievements and feedback dashboard. */
(function(){
"use strict";
var session=null,lessons=(window.OFFICE_CLASS_DATA||{}).lessons||[];
function $(id){return document.getElementById(id)}
function esc(t){return String(t===null||t===undefined?"":t).replace(/[&<>"']/g,function(x){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[x]})}
function notice(id,message,isError){var n=$(id);n.hidden=false;n.textContent=message;n.className="notice"+(isError?" warning":"")}
function statusLabel(status){return {accepted:"Зачтено",revision:"На доработке",submitted:"На проверке"}[status]||"Не сдавалась"}
function formatDate(raw){if(!raw)return "—";var d=new Date(raw);return isNaN(d.getTime())?raw:d.toLocaleString("ru-RU")}
function lessonTitle(number){var item=lessons.find(function(l){return l.id===number});return item?item.title:"Урок "+number}
function lessonLink(number,tab){return "index.html#lesson="+number+"&tab="+(tab||"slides")}
async function request(path,method,payload){
 var args={credentials:"same-origin",cache:"no-store",method:method||"GET"};
 if(method&&method!=="GET"){args.headers={"Content-Type":"application/json","X-CSRF-Token":session.csrf_token};args.body=JSON.stringify(payload||{})}
 var response=await fetch(path,args),body=await response.json();
 if(!response.ok)throw Error(body.error||"Ошибка сервера");return body
}
async function initialize(){
 try{
  var r=await fetch("api/auth/me",{credentials:"same-origin",cache:"no-store"});
  if(!r.ok){location.replace("login.html");return}
  session=await r.json();var u=session.user;
  $("identity").textContent=u.display_name+" · "+u.username+(u.group_name?" · "+u.group_name:"");
  if(u.must_change_password)notice("passwordNotice","Сначала замени временный пароль, чтобы отправлять работы и сохранять результаты.",true);
  if(u.role==="teacher"){
   document.querySelector(".stats").hidden=true;
   document.querySelector(".panel:nth-of-type(3)").hidden=true;
   document.querySelector(".panel:nth-of-type(4)").hidden=true;
   document.querySelector(".dash-hero h1").textContent="Настройки аккаунта преподавателя";
   document.querySelector(".dash-hero .button").href="teacher.html";
   document.querySelector(".dash-hero .button").textContent="Кабинет преподавателя →";
   document.querySelector(".eyebrow").textContent="ПРОФИЛЬ ПРЕПОДАВАТЕЛЯ";
   return
  }
  loadProgress();loadWorks();
 }catch(err){notice("sessionError",err.message,true)}
}
async function loadProgress(){
 try{
  var data=await request("api/progress"),summary=data.summary;
  $("statVisited").textContent=summary.viewed+" / 13";
  $("statTrained").textContent=summary.trained+" / 13";
  $("statAccepted").textContent=summary.accepted+" / 13";
  $("statRevision").textContent=summary.needs_revision;
  $("overallBar").style.width=Math.round(summary.completed/13*100)+"%";
  $("overallText").textContent=summary.completed+" из 13 зачтённых работ";
  $("lessonsGrid").innerHTML=data.lessons.map(function(l){
   var state=l.submission_status,trained=l.attempts>0;
   var pills='<span class="lp-pill">'+(l.visited?"✓ Материал открыт":"Не изучено")+'</span>'+
    '<span class="lp-pill">'+(trained?"Тренажёр: "+l.best_percent+"%":"Без тренажёра")+'</span>'+
    '<span class="lp-pill '+esc(state||"")+'">'+esc(statusLabel(state))+'</span>';
   var comment=state==="revision"&&l.submission_feedback?
    '<div class="lp-feedback"><strong>Замечания преподавателя:</strong> '+esc(l.submission_feedback)+'</div>':'';
   var action=state==="revision"?"Исправить и отправить снова":state==="accepted"?"Посмотреть тему":"Открыть практику";
   return '<div class="lesson-progress-card"><div class="lp-top"><span class="lp-number">'+String(l.lesson).padStart(2,"0")+'</span>'+
    '<a class="lp-title" href="'+lessonLink(l.lesson,"slides")+'">'+esc(lessonTitle(l.lesson))+'</a></div>'+
    '<div class="lp-meta">'+pills+'</div>'+comment+
    '<a class="lp-link" href="'+lessonLink(l.lesson,"practice")+'">'+esc(action)+' →</a></div>'
  }).join("");
 }catch(e){$("lessonsGrid").innerHTML='<div class="empty-state">'+esc(e.message)+'</div>'}
}
async function loadWorks(){
 try{
  var rows=await request("api/submissions");
  $("worksList").innerHTML=rows.length?rows.map(function(r){
   var state=r.status||"submitted",feedback=r.feedback?
      '<div class="work-feedback"><strong>Комментарий преподавателя:</strong>'+esc(r.feedback)+'</div>':'';
   var revision=state==="revision"?
      '<a class="mini-button" href="'+lessonLink(r.lesson,"practice")+'">Отправить исправление →</a>':'';
   var revised=r.revision_of?'<span>Повторная отправка</span>':'';
   return '<article class="work-card"><div class="work-main"><h3>'+esc(lessonTitle(r.lesson))+'</h3>'+
    '<div class="work-meta"><span>'+esc(r.filename)+'</span><span>'+esc(formatDate(r.created_at))+'</span>'+revised+'</div>'+feedback+'</div>'+
    '<div class="work-actions"><span class="work-status '+esc(state)+'">'+esc(statusLabel(state))+'</span>'+
    '<button type="button" class="mini-button" data-download="'+esc(r.id)+'" data-filename="'+esc(r.filename)+'">↓ Скачать</button>'+revision+'</div></article>';
  }).join(""):'<div class="empty-state">Пока нет отправленных работ. Открой практику в нужной теме.</div>';
 }catch(e){$("worksList").innerHTML='<div class="empty-state">'+esc(e.message)+'</div>'}
}
$("worksList").addEventListener("click",async function(e){
 var b=e.target.closest("[data-download]");if(!b)return;b.disabled=true;
 try{
  var response=await fetch("api/submissions/"+b.dataset.download+"/file",{credentials:"same-origin",cache:"no-store"});
  if(!response.ok){var body=await response.json();throw Error(body.error||"Файл недоступен")}
  var file=await response.blob(),url=URL.createObjectURL(file),a=document.createElement("a");
  a.href=url;a.download=b.dataset.filename||"work.ods";a.click();
  setTimeout(function(){URL.revokeObjectURL(url)},1500);
 }catch(err){notice("worksMessage",err.message,true)}finally{b.disabled=false}
});
$("refreshProgress").addEventListener("click",loadProgress);
$("refreshWorks").addEventListener("click",loadWorks);
$("passwordForm").addEventListener("submit",async function(e){
 e.preventDefault();var current=$("currentPassword").value,next=$("newPassword").value,again=$("confirmPassword").value;
 if(next!==again){notice("passwordNotice","Новый пароль и подтверждение не совпадают.",true);return}
 var b=this.querySelector('button[type="submit"]');b.disabled=true;
 try{await request("api/auth/change-password","POST",{current_password:current,new_password:next});
  this.reset();if(session)session.user.must_change_password=false;
  notice("passwordNotice","Пароль успешно изменён. Теперь можно сохранять результаты.",false)}
 catch(err){notice("passwordNotice",err.message,true)}finally{b.disabled=false}
});
$("logout").addEventListener("click",async function(){
 try{if(session)await request("api/auth/logout","POST",{})}catch(e){}
 location.replace("login.html");
});
initialize();
})();
