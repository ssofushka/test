'use strict';
(function(){
  const root=document.getElementById('root');
  const toastNode=document.getElementById('toast');
  const labels=[['theory','Теория'],['video','Видео'],['practice','Практика'],['check','Проверка']];
  const counts={7:17,10:19,11:21,12:20,13:16};
  const storeKey='office-class-progress-v2';
  const state={course:null,quizzes:{},media:{},id:7,tab:'theory',page:1,flip:false,teacherToken:sessionStorage.getItem('office_teacher_token')||'',slidesText:{},practiceText:{},progress:readProgress()};
  function readProgress(){try{return JSON.parse(localStorage.getItem(storeKey)||'{"done":{},"scores":{}}')}catch(e){return {done:{},scores:{}}}}
  function saveProgress(){localStorage.setItem(storeKey,JSON.stringify(state.progress))}
  function e(s){return String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;','"':'&#39;'}[c]))}
  function lesson(id){return state.course.lessons.find(x=>x.id===Number(id))}
  function media(id,key){return state.media[String(id)]&&state.media[String(id)][key]}
  function nDone(){return Object.values(state.progress.done).filter(Boolean).length}
  function notify(s){toastNode.textContent=s;toastNode.classList.add('visible');setTimeout(()=>toastNode.classList.remove('visible'),3500)}
  function icon(name){return '<img src="/icons/'+name+'.svg" alt="" width="20" height="20">'}
  function button(label,action,extra){return '<button class="btn '+(extra||'')+'" data-action="'+action+'">'+label+'</button>'}
  async function load(){
    try{
      const responses=await Promise.all([fetch('/data/course.json'),fetch('/data/quizzes.json'),fetch('/api/media')]);
      if(!responses[0].ok||!responses[1].ok)throw new Error('Файлы содержания недоступны');
      state.course=await responses[0].json();
      state.quizzes=await responses[1].json();
      state.media=responses[2].ok?await responses[2].json():{};
      // Source-backed text previews while original PDF slide decks are prepared.
      const contentFiles=[
        '/data/slide-text.json','/data/slides-09.json',
        '/data/practice-text-06-07.json','/data/practice-text-08-09.json',
        '/data/practice-text-10-11.json','/data/practice-text-12-13.json'
      ];
      const loaded=await Promise.all(contentFiles.map(async url=>{
        try{const response=await fetch(url);return response.ok?await response.json():null}catch(_){return null}
      }));
      state.slidesText=loaded[0]||{};
      if(Array.isArray(loaded[1]))state.slidesText['9']=loaded[1];
      state.practiceText=Object.assign({},...(loaded.slice(2).filter(Boolean)));
      render();
    }catch(error){root.innerHTML='<div class="wrap"><div class="error">Не удалось загрузить сайт: '+e(error.message)+'. Запустите python server.py из папки проекта.</div></div>'}
  }
  function home(){
    const total=state.course.lessons.length,done=nDone(),pct=Math.round(done/total*100);
    const featured=state.course.lessons.find(x=>!state.progress.done[x.id])||state.course.lessons[0];
    return '<div class="wrap"><section class="hero"><div><div class="eyebrow">Интерактивный учебный курс</div><h1>Офисные<br>технологии</h1><p>LibreOffice Calc: изучение электронных таблиц, практические задания, мультимедийные объяснения и проверка знаний.</p><div class="row"><a class="btn btn-white" href="#/lesson/'+featured.id+'">Начать обучение →</a><a class="btn" href="#/course">Смотреть содержание</a></div></div><div class="hero-art" aria-hidden="true"><div class="mini-head">▦ &nbsp; Электронная таблица</div><div class="mini-grid">'+['Товар','Цена','Кол-во','Сумма','Пирожок','35','18','630','Булочка','30','12','360','Чай','15','30','450','Итого','','','1440'].map((x,i)=>'<span class="'+(i>15?'accent':'')+'">'+x+'</span>').join('')+'</div></div></section><div class="metrics"><div class="metric"><b>'+total+'</b><span>тем учебника</span></div><div class="metric"><b>'+done+'</b><span>тем отмечено пройденными</span></div><div class="metric"><b>'+pct+'%</b><span>личный прогресс</span><div class="progress"><i style="width:'+pct+'%"></i></div></div></div>'+cards()+'</div>';
  }
  function cards(){
    return '<section><div class="section-top"><div><h2>Содержание курса</h2><p class="sub">От первых формул до собственного дашборда</p></div><span class="sub">'+state.course.lessons.length+' тем</span></div><div class="cards">'+state.course.lessons.map(l=>'<a class="course-card" href="#/lesson/'+l.id+'"><div><div class="number">ТЕМА '+String(l.id).padStart(2,'0')+'</div><strong>'+e(l.title)+'</strong><p>'+e(l.description)+'</p></div><span class="state">'+(state.progress.done[l.id]?'✓ Пройдено':'Открыть тему ↗')+'</span></a>').join('')+'</div></section>';
  }
  function sidebar(){
    return '<aside class="sidebar"><h3>Содержание курса</h3>'+state.course.lessons.map(l=>'<a class="side-btn '+(l.id===state.id?'active':'')+'" href="#/lesson/'+l.id+'"><b>'+String(l.id).padStart(2,'0')+'</b><span>'+e(l.title)+(state.progress.done[l.id]?' ✓':'')+'</span></a>').join('')+'</aside>';
  }
  function lessonView(){
    const l=lesson(state.id);
    return '<div class="layout">'+sidebar()+'<section class="lesson-main"><a class="breadcrumb" href="#/course">← Все темы</a><header class="lesson-head"><div class="eyebrow">Тема '+l.id+' из '+state.course.lessons.length+'</div><h1>'+e(l.title)+'</h1><p>'+e(l.description)+'</p></header><nav class="tabs" aria-label="Разделы урока">'+labels.map(pair=>'<button type="button" class="tab '+(state.tab===pair[0]?'active':'')+'" data-action="tab" data-tab="'+pair[0]+'" aria-current="'+(state.tab===pair[0]?'page':'false')+'">'+icon(pair[0]==='check'?'check':pair[0])+' '+pair[1]+'</button>').join('')+'</nav><div id="lesson-panel">'+(state.tab==='theory'?theoryView(l):state.tab==='video'?videoView(l):state.tab==='practice'?practiceView(l):checkingView(l))+'</div><div class="lesson-footer"><a class="btn" '+(l.id===1?'aria-disabled="true" style="visibility:hidden"':'href="#/lesson/'+(l.id-1)+'"')+'>← Предыдущая тема</a><button type="button" class="btn '+(!state.progress.done[l.id]?'btn-primary':'')+'" data-action="toggle-done">'+(state.progress.done[l.id]?'✓ Пройдено · изменить':'Отметить тему пройденной')+'</button><a class="btn" '+(l.id===state.course.lessons.length?'aria-disabled="true" style="visibility:hidden"':'href="#/lesson/'+(l.id+1)+'"')+'>Следующая тема →</a></div></section></div>';
  }
  function missing(heading,description){return '<div class="empty"><h3>'+e(heading)+'</h3><p>'+e(description)+'</p></div>'}
  function theoryView(l){
    const deck=media(l.id,'slides');
    const pages=state.slidesText[String(l.id)]||[];
    const pageMax=deck?.pages||pages.length||counts[l.id]||null;
    const sourcePage=pages.length
      ? '<div id="pdf-paper" class="pdf-paper slide-text-page"><div class="slide-source-kicker">ПРЕЗЕНТАЦИЯ · ТЕМА '+l.id+' · СЛАЙД '+state.page+' ИЗ '+pages.length+'</div><pre class="source-slide-text">'+e(pages[state.page-1]||'')+'</pre></div>'
      : missing('Презентация готовится к публикации','Исходный материал: '+l.source.presentation+'. Преподаватель может загрузить PDF в панели управления.');
    const frame=deck
      ? '<div id="pdf-paper" class="pdf-paper"><iframe title="Презентация: '+e(l.title)+'" src="'+e(deck.url)+'#page='+state.page+'&toolbar=0&view=FitH"></iframe></div>'
      : sourcePage;
    const available=!!deck||pages.length>0;
    return '<section class="panel"><div class="row between"><div><h2>Теоретический материал</h2><p class="sub">'+(deck?'Оригинальные слайды с анимированным перелистыванием.':pages.length?'Текст слайдов из загруженной презентации.':'Материалы урока готовятся к публикации.')+'</p></div>'+(deck?'<a class="btn btn-small" target="_blank" rel="noopener" href="'+e(deck.url)+'">Открыть PDF ↗</a>':'')+'</div><div class="pdf-stage">'+frame+'</div><div class="row between"><button class="btn" data-action="prev-page" '+(!available||state.page===1?'disabled':'')+'>← Назад</button><span class="sub">'+(available?'Слайд '+state.page+(pageMax?' из '+pageMax:''):'Презентация пока недоступна')+'</span><button class="btn btn-primary" data-action="next-page" '+(!available||(pageMax&&state.page>=pageMax)?'disabled':'')+'>Вперёд →</button></div><p class="note-small" style="margin-top:17px">'+(deck?'Открыта PDF-копия оригинальной презентации.':'Это текстовая версия слайдов, извлечённая из презентации. Чтобы увидеть оригинальное оформление, нужно добавить PDF-копию в кабинет преподавателя.')+'</p></section>';
  }
  function videoView(l){
    const video=media(l.id,'video');
    return '<section class="panel"><h2>Видеоурок</h2><p class="sub">Пошаговое объяснение с выделением важных элементов таблицы и формул.</p><div class="video-wrap">'+(video?'<video controls preload="metadata" playsinline src="'+e(video.url)+'">Ваш браузер не поддерживает воспроизведение видео.</video>':missing('Видеоурок в подготовке','Для этой темы ещё не добавлен MP4. Видео можно загрузить через раздел преподавателя.'))+'</div></section>';
  }
  function fileCard(l,key,title,subtitle){
    const m=media(l.id,key);
    if(!m)return '<div class="file-card disabled"><div><strong>'+title+'</strong><small>'+subtitle+' · файл ещё не размещён</small></div><span class="sub">—</span></div>';
    return '<div class="file-card"><div><strong>'+title+'</strong><small>'+e(m.filename)+'</small></div><a class="btn btn-small" href="'+e(m.url)+'" download="'+e(m.filename)+'">Скачать ↓</a></div>';
  }
  function practiceView(l){
    const r=media(l.id,'assignment');
    const docs=state.practiceText[String(l.id)]||[];
    const preview=docs.length?'<div class="assignment-preview"><h3>Условие практикума</h3>'+docs.map(p=>'<pre class="assignment-document">'+e(p)+'</pre>').join('')+'</div>':'';
    const bank=state.practiceText['13-topics']||[];
    const bankPreview=l.id===13&&bank.length&&!media(l.id,'topics')?'<div class="assignment-preview"><h3>Банк тем для итогового проекта</h3>'+bank.map(p=>'<pre class="assignment-document">'+e(p)+'</pre>').join('')+'</div>':'';
    return '<section class="panel"><h2>Практическая работа</h2><p class="sub">Изучи условие и скачай файл-заготовку. Выполненную работу отправь в разделе «Проверка».</p><div class="files">'+fileCard(l,'assignment','Условие задания','PDF')+fileCard(l,'template','Файл-заготовка','ODS')+fileCard(l,'example','Файл-образец','ODS')+(l.id===13?fileCard(l,'topics','Банк тем проекта','PDF'):'')+'</div>'+(r?'<div class="pdf-stage"><div class="pdf-paper"><iframe title="Задание" src="'+e(r.url)+'#toolbar=0"></iframe></div></div>':preview||'<div class="notice">Файлы для этой темы ещё не опубликованы. Название исходного задания: '+e(l.source.assignment||'см. материалы курса')+'.</div>')+bankPreview+(preview&&!r?'<p class="note-small">Текст получен из исходного PDF. Для получения файла с исходным оформлением воспользуйся ссылкой после его публикации преподавателем.</p>':'')+'</section>';
  }
  function checkingView(l){
    const q=state.quizzes[String(l.id)]||[];
    return '<section class="panel"><h2>Проверка знаний</h2><p class="sub">Ответь на вопросы по изученной теме.</p><form id="quiz-form">'+q.map((entry,i)=>'<div class="quiz-card"><strong>'+(i+1)+'. '+e(entry[0])+'</strong>'+entry[1].map((answer,j)=>'<label class="answer"><input type="radio" name="q'+i+'" value="'+j+'" required><span>'+e(answer)+'</span></label>').join('')+'</div>').join('')+'<div class="row"><button type="submit" class="btn btn-primary">Проверить ответы</button>'+(state.progress.scores[l.id]!==undefined?'<span class="sub">Последний результат: '+state.progress.scores[l.id]+' / '+q.length+'</span>':'')+'</div><div id="quiz-result" aria-live="polite"></div></form><hr class="section-divider"><h2>Сдать выполненную работу</h2><p class="sub">Файл сохранится на сервере и будет доступен преподавателю в журнале работ.</p><form id="submission-form" enctype="multipart/form-data"><label class="field">Имя или идентификатор учащегося <input name="student" required maxlength="100" placeholder="Например, Иван Петров"></label><label class="field">Группа (необязательно) <input name="group_name" maxlength="70" placeholder="Название группы"></label><label class="field">Выполненная работа <input type="file" name="file" accept=".ods,.xlsx,.xls,.pdf,.zip" required></label><div class="row"><button type="submit" class="btn btn-primary">Отправить работу</button><span class="note-small">ODS, XLSX, XLS, PDF, ZIP · до 20 МБ</span></div><div id="submission-result" aria-live="polite"></div></form></section>';
  }
  function teacher(){
    const opts=state.course.lessons.map(l=>'<option value="'+l.id+'">'+l.id+'. '+e(l.title)+'</option>').join('');
    return '<div class="wrap"><div class="section-top"><div><h2>Кабинет преподавателя</h2><p class="sub">Управление материалами курса и проверка загруженных работ.</p></div></div><section class="panel"><label class="field">Ключ доступа преподавателя <input id="token" type="password" placeholder="OFFICE_TEACHER_TOKEN" value="'+e(state.teacherToken)+'"></label><button class="btn btn-primary" data-action="save-token">Войти</button><div class="notice">Ключ задаётся на сервере через переменную окружения OFFICE_TEACHER_TOKEN. Храни его только у преподавателя.</div></section><div class="teacher-grid" style="margin-top:18px"><section class="panel"><h2>Добавить учебный материал</h2><form id="material-form"><label class="field">Тема <select name="lesson_id">'+opts+'</select></label><label class="field">Тип материала <select name="kind"><option value="slides">Презентация (PDF)</option><option value="video">Видеоурок (MP4)</option><option value="assignment">Условие (PDF)</option><option value="template">Заготовка (ODS)</option><option value="example">Образец (ODS)</option><option value="topics">Банк тем (PDF)</option></select></label><label class="field">Количество слайдов (для презентации) <input name="pages" type="number" min="1" max="200" placeholder="Необязательно"></label><label class="field">Файл <input type="file" name="file" required></label><button class="btn btn-primary" type="submit">Загрузить материал</button><div id="material-result"></div></form></section><section class="panel"><h2>Сданные работы</h2><button class="btn btn-primary" data-action="refresh-submissions">Обновить список</button><div id="submissions" style="margin-top:18px" class="sub">Выполните вход, чтобы просмотреть работы.</div></section></div></div>';
  }
  function render(){
    const route=location.hash||'#/';
    if(route==='#/'||route==='#/course'){root.innerHTML=route==='#/'?home():'<div class="wrap">'+cards()+'</div>';return}
    if(route==='#/teacher'){root.innerHTML=teacher();return}
    const m=route.match(/^#\/lesson\/(\d+)(?:\/(theory|video|practice|check))?$/);
    if(m){const id=Number(m[1]);if(lesson(id)){if(id!==state.id){state.id=id;state.page=1}if(m[2])state.tab=m[2];root.innerHTML=lessonView();return}}
    root.innerHTML='<div class="wrap"><h2>Страница не найдена</h2><p><a class="text-link" href="#/">На главную</a></p></div>';
  }
  function flipTo(page){
    const slides=state.slidesText[String(state.id)]||[];
    if(state.flip||(!media(state.id,'slides')&&!slides.length))return;
    const max=media(state.id,'slides')?.pages||slides.length||counts[state.id]||200;
    if(page<1||page>max||page===state.page)return;
    const target=document.getElementById('pdf-paper');
    if(!target)return;
    state.flip=true;target.classList.add('out');
    setTimeout(()=>{state.page=page;state.flip=false;render()},270);
  }
  async function handleSubmit(form,output){
    const button=form.querySelector('button[type="submit"]');
    const file=form.querySelector('input[type="file"]')?.files?.[0];
    if(!file||file.size>20*1024*1024){output.className='error';output.textContent='Выбери файл размером до 20 МБ.';return}
    const fd=new FormData(form);fd.append('lesson_id',state.id);
    button.disabled=true;output.className='sub';output.textContent='Отправка файла…';
    try{const r=await fetch('/api/submissions',{method:'POST',body:fd});const response=await r.json();if(!r.ok)throw Error(response.error||'Ошибка отправки');output.className='success';output.textContent='Работа получена. Номер сдачи: '+response.id+'. Файл: '+response.filename+'.';form.reset()}catch(err){output.className='error';output.textContent='Не удалось отправить работу: '+err.message}finally{button.disabled=false}
  }
  async function uploadMaterial(form,output){
    if(!state.teacherToken){output.className='error';output.textContent='Сначала укажите ключ преподавателя.';return}
    const button=form.querySelector('button[type="submit"]');
    button.disabled=true;output.className='sub';output.textContent='Загрузка…';
    try{const fd=new FormData(form);const r=await fetch('/api/materials',{method:'POST',headers:{Authorization:'Bearer '+state.teacherToken},body:fd});const data=await r.json();if(!r.ok)throw Error(data.error||'Не удалось загрузить');state.media=await (await fetch('/api/media')).json();output.className='success';output.textContent='Материал опубликован: '+data.filename;form.querySelector('input[type=file]').value='';notify('Материал доступен в уроке')}catch(err){output.className='error';output.textContent=err.message}finally{button.disabled=false}
  }
  async function refreshSubmissions(){
    const view=document.getElementById('submissions');if(!view)return;view.textContent='Загрузка…';
    try{const r=await fetch('/api/submissions',{headers:{Authorization:'Bearer '+state.teacherToken}});const data=await r.json();if(!r.ok)throw Error(data.error||'Нет доступа');
      if(!data.length){view.innerHTML='<p class="sub">Пока никто не отправил работу.</p>';return}
      view.innerHTML='<div class="tablewrap"><table class="data-table"><thead><tr><th>Тема</th><th>Учащийся</th><th>Группа</th><th>Дата</th><th>Файл</th></tr></thead><tbody>'+data.map(x=>'<tr><td>'+x.lesson_id+'</td><td>'+e(x.student)+'</td><td>'+e(x.group_name)+'</td><td>'+e(x.created_at.replace('T',' ').slice(0,16))+'</td><td><button class="btn btn-small" data-action="download-submission" data-id="'+e(x.id)+'">'+e(x.filename)+' ↓</button></td></tr>').join('')+'</tbody></table></div>'
    }catch(err){view.className='error';view.textContent='Ошибка: '+err.message}
  }
  async function downloadSubmission(id){
    try{const r=await fetch('/api/submissions/'+encodeURIComponent(id)+'/file',{headers:{Authorization:'Bearer '+state.teacherToken}});if(!r.ok)throw Error('Не удалось скачать');const blob=await r.blob();const name=decodeURIComponent(r.headers.get('X-Download-Name')||'work.ods');const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000)}catch(err){notify(err.message)}
  }
  root.addEventListener('click',event=>{
    const b=event.target.closest('[data-action]');if(!b)return;
    const a=b.dataset.action;
    if(a==='tab'){state.tab=b.dataset.tab;state.page=1;render()}
    if(a==='prev-page')flipTo(state.page-1);
    if(a==='next-page')flipTo(state.page+1);
    if(a==='toggle-done'){state.progress.done[state.id]=!state.progress.done[state.id];saveProgress();render();notify(state.progress.done[state.id]?'Тема отмечена пройденной':'Отметка снята')}
    if(a==='save-token'){state.teacherToken=document.getElementById('token').value.trim();sessionStorage.setItem('office_teacher_token',state.teacherToken);refreshSubmissions()}
    if(a==='refresh-submissions')refreshSubmissions();
    if(a==='download-submission')downloadSubmission(b.dataset.id);
  });
  root.addEventListener('submit',async event=>{
    event.preventDefault();
    const form=event.target;
    if(form.id==='quiz-form'){
      const questions=state.quizzes[String(state.id)]||[];let score=0;
      for(let i=0;i<questions.length;i++){
        const checked=form.querySelector('input[name="q'+i+'"]:checked');
        if(!checked){notify('Ответь на все вопросы');return}
        if(Number(checked.value)===questions[i][2])score++;
      }
      state.progress.scores[state.id]=score;saveProgress();
      const node=document.getElementById('quiz-result');node.className='success';node.textContent='Верных ответов: '+score+' из '+questions.length+'. Результат сохранён в этом браузере.';
    }
    if(form.id==='submission-form')await handleSubmit(form,document.getElementById('submission-result'));
    if(form.id==='material-form')await uploadMaterial(form,document.getElementById('material-result'));
  });
  window.addEventListener('hashchange',()=>{state.tab='theory';state.page=1;render();window.scrollTo(0,0)});
  load();
})();