(() => {
  'use strict';
  const app = document.getElementById('app');
  const state = {
    page: 'dashboard', dashboard: null, shipments: [], shipmentsTotal: 0, shipmentsPages: 1, companies: [],
    query: '', dateFrom: '', dateTo: '', companyId: '', warningsOnly: false,
    pageNo: 1, pageSize: 100, modal: null, preview: null, busy: false, notice: '', noticeType: 'info',
    driveStatus: null, driveBackups: [],
  };

  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const num = (v) => Number(v || 0).toLocaleString('th-TH');
  const money = (v) => Number(v || 0).toLocaleString('th-TH', {minimumFractionDigits:2, maximumFractionDigits:2});
  const dateLabel = (v) => {
    if (!v) return '—';
    const d = new Date(`${v}T00:00:00`);
    return Number.isNaN(d.getTime()) ? esc(v) : new Intl.DateTimeFormat('th-TH', {dateStyle:'medium'}).format(d);
  };
  const today = () => new Date().toISOString().slice(0,10);

  async function api(url, options = {}) {
    const headers = new Headers(options.headers || {});
    if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
    const response = await fetch(url, {...options, headers});
    if (!response.ok) {
      let message = `${response.status} ${response.statusText}`;
      try { const body = await response.json(); message = body.detail || body.message || message; } catch {}
      throw new Error(message);
    }
    if (response.status === 204) return null;
    const type = response.headers.get('content-type') || '';
    return type.includes('application/json') ? response.json() : response;
  }
  function notify(message, type = 'success') { state.notice = message; state.noticeType = type; render(); }
  function clearNotice() { state.notice = ''; }

  function shell(content) {
    const nav = [
      ['dashboard','ภาพรวม','▦'], ['shipments','ประวัติ EMS','▤'], ['companies','บริษัท / ลูกค้า','▥'],
      ['import','นำเข้าข้อมูล','⇧'], ['backup','สำรองข้อมูล','◈']
    ];
    return `<div class="layout">
      <aside class="sidebar">
        <div class="brand"><div class="brand-mark">E</div><div><strong>EMS Management</strong><small>PRO • PYTHON EDITION</small></div></div>
        <nav class="nav">${nav.map(([id,label,icon]) => `<button class="nav-item ${state.page===id?'active':''}" data-page="${id}"><span class="nav-icon">${icon}</span>${label}</button>`).join('')}</nav>
        <div class="sidebar-bottom"><span class="status-dot"></span> ระบบจัดการ EMS<br><small>FastAPI · Database · PWA</small></div>
      </aside>
      <main class="main">
        <header class="topbar"><div><div class="eyebrow">EMS OFFICE WORKSPACE</div><h1>${pageTitle()}</h1></div><div class="top-actions"><button class="btn secondary" data-action="print">พิมพ์รายงาน</button><button class="btn primary" data-action="add">＋ เพิ่มรายการ</button></div></header>
        ${state.notice ? `<div class="notice ${state.noticeType}" role="status">${esc(state.notice)}<button data-action="dismiss" aria-label="ปิด">×</button></div>`:''}
        <section class="content">${content}</section>
        <footer>EMS Management Pro · Python Backend · ข้อมูลอยู่ในฐานข้อมูลของเซิร์ฟเวอร์</footer>
      </main>
    </div>${modalMarkup()}`;
  }
  function pageTitle() { return ({dashboard:'ภาพรวมระบบ',shipments:'ประวัติการส่ง EMS',companies:'บริษัทและลูกค้า',import:'นำเข้าและตรวจสอบข้อมูล',backup:'สำรองและกู้คืนข้อมูล'})[state.page] || 'EMS Management Pro'; }

  function dashboardView() {
    const d = state.dashboard || {};
    const cards = [
      ['พัสดุทั้งหมด', d.total_shipments, 'จำนวนครั้งที่ส่งสะสม', 'teal'],
      ['บริษัท / ลูกค้า', d.company_count, 'ชื่อบริษัทที่รวมแล้ว', 'blue'],
      ['ส่งวันนี้', d.today_count, 'รายการในวันนี้', 'purple'],
      ['ส่งเดือนนี้', d.month_count, 'รายการในเดือนนี้', 'gold'],
      ['ยอดค่าส่งเดือนนี้', money(d.month_cost), 'บาท', 'teal'],
      ['ยอดค่าส่งสะสม', money(d.total_cost), 'บาท', 'blue'],
      ['รอตรวจสอบ', d.warning_count, 'รายการมีคำเตือน', 'gold'],
      ['ไม่มีเลข EMS', d.missing_tracking, 'รายการต้องตรวจข้อมูล', 'red'],
    ];
    const bars = (d.companies || []).slice(0,8);
    const max = Math.max(1, ...bars.map(x => x.count || 0));
    return `<div class="page-intro"><div><h2>สรุปการจัดส่ง</h2><p>ภาพรวมจำนวนครั้งที่ส่งและค่าใช้จ่ายจากประวัติทั้งหมด</p></div><div class="quick-actions"><button class="btn secondary" data-page="import">นำเข้าไฟล์</button><button class="btn secondary" data-action="export">ส่งออก Excel</button></div></div>
      <div class="stat-grid">${cards.map(([label,value,sub,color])=>`<article class="stat-card ${color}"><div class="stat-label">${label}</div><div class="stat-value">${value===undefined?'—':value}</div><div class="stat-sub">${sub}</div></article>`).join('')}</div>
      <div class="dashboard-grid">
        <section class="panel"><div class="panel-head"><div><h3>บริษัทที่ส่งมากที่สุด</h3><p>เรียงตามจำนวนครั้งที่ส่ง ไม่ได้นับจำนวนบริษัทซ้ำ</p></div><button class="text-button" data-page="companies">ดูทั้งหมด →</button></div>
          ${bars.length ? `<div class="ranking">${bars.map((b,i)=>`<div class="rank-row"><div class="rank-num">${i+1}</div><div class="rank-body"><div class="rank-title"><strong>${esc(b.name)}</strong><span>${num(b.count)} ครั้ง</span></div><div class="bar"><i style="width:${Math.max(2,(b.count/max)*100)}%"></i></div></div><div class="rank-total">฿${money(b.total_cost)}</div></div>`).join('')}</div>` : empty('ยังไม่มีข้อมูลบริษัท','เพิ่มรายการ EMS หรือนำเข้าไฟล์เพื่อเริ่มใช้งาน')}</section>
        <section class="panel"><div class="panel-head"><div><h3>รายการล่าสุด</h3><p>การส่งพัสดุที่บันทึกล่าสุด</p></div><button class="text-button" data-page="shipments">ดูประวัติ →</button></div>
          ${d.recent?.length ? `<div class="compact-list">${d.recent.slice(0,7).map(r=>`<div class="compact-item"><div class="mini-icon">EMS</div><div class="compact-main"><strong>${esc(r.company||'ไม่ระบุบริษัท')}</strong><small>${esc(r.tracking||'ไม่มีเลข EMS')} · ${dateLabel(r.date)}</small></div><b>${r.cost==null?'—':'฿'+money(r.cost)}</b></div>`).join('')}</div>` : empty('ยังไม่มีประวัติ','เพิ่มรายการใหม่หรือไปที่เมนูนำเข้าข้อมูล')}</section>
      </div>
      <div class="period-strip"><div><strong>สัปดาห์นี้</strong><span>${num(d.week_count)} ครั้ง</span></div><div><strong>ปีนี้</strong><span>${num(d.year_count)} ครั้ง</span></div><div><strong>บริษัทที่ส่งซ้ำ</strong><span>${num((d.companies||[]).filter(x=>x.count>1).length)} บริษัท</span></div><div><strong>ฐานข้อมูล</strong><span>พร้อมใช้งาน</span></div></div>`;
  }

  function empty(title, detail) { return `<div class="empty"><div class="empty-mark">◎</div><strong>${title}</strong><p>${detail}</p></div>`; }

  function shipmentView() {
    const rows = state.shipments || [];
    return `<div class="page-intro"><div><h2>ประวัติการส่งทั้งหมด</h2><p>แต่ละครั้งส่งเป็นคนละรายการ สามารถค้นหา แก้ไข และตรวจสอบเลขซ้ำได้</p></div><div class="quick-actions"><button class="btn secondary" data-action="export">ส่งออก Excel</button><button class="btn secondary" data-action="print">พิมพ์หน้านี้</button></div></div>
      <section class="panel filters"><div class="filter-row"><input id="search" class="input" placeholder="ค้นหาบริษัท เลข EMS ผู้รับ หรือหมายเหตุ…" value="${esc(state.query)}"><input id="date-from" class="input date-input" type="date" value="${esc(state.dateFrom)}"><input id="date-to" class="input date-input" type="date" value="${esc(state.dateTo)}"><select id="company-filter" class="input"><option value="">ทุกบริษัท</option>${state.companies.map(c=>`<option value="${c.id}" ${String(state.companyId)===String(c.id)?'selected':''}>${esc(c.name)}</option>`).join('')}</select><label class="check-filter"><input type="checkbox" id="warning-filter" ${state.warningsOnly?'checked':''}> เฉพาะรายการเตือน</label><button class="btn secondary" data-action="filter">ค้นหา</button><button class="btn quiet" data-action="reset-filter">ล้างตัวกรอง</button></div><div class="filter-meta">พบ <strong>${num(state.shipmentsTotal)}</strong> รายการ</div></section>
      <section class="panel table-panel">${rows.length?`<div class="table-wrap"><table><thead><tr><th>วันที่ส่ง</th><th>บริษัท / ลูกค้า</th><th>เลข EMS</th><th>ผู้รับ / เบอร์โทร</th><th>ค่าส่ง</th><th>สถานะ</th><th>ตรวจสอบ</th><th>จัดการ</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${dateLabel(r.date)}</td><td><strong>${esc(r.company||'—')}</strong><small class="cell-sub">${esc(r.service||'')}</small></td><td><span class="tracking">${esc(r.tracking||'—')}</span></td><td>${esc(r.recipient||'—')}<small class="cell-sub">${esc(r.recipient_phone||'')}</small></td><td>${r.cost==null?'—':'฿'+money(r.cost)}</td><td><span class="pill ${statusClass(r.status)}">${esc(r.status||'ส่งแล้ว')}</span></td><td>${r.warnings?.length?`<span class="pill warning" title="${esc(r.warnings.join(' | '))}">ตรวจสอบ ${r.warnings.length}</span>`:'<span class="pill good">ปกติ</span>'}</td><td><div class="row-actions"><button class="icon-btn" title="แก้ไข" data-action="edit" data-id="${r.id}">✎</button><button class="icon-btn danger" title="ลบ" data-action="delete" data-id="${r.id}">×</button></div></td></tr>`).join('')}</tbody></table></div>`:empty('ไม่พบรายการ EMS','ลองเปลี่ยนคำค้นหาหรือนำเข้าข้อมูล')}<div class="table-footer"><span>หน้า ${num(state.pageNo)} / ${num(state.shipmentsPages)} · แสดง ${num(rows.length)} จาก ${num(state.shipmentsTotal)} รายการ</span><div class="pagination"><button class="btn small secondary" data-action="page-prev" ${state.pageNo<=1?'disabled':''}>ก่อนหน้า</button><button class="btn small secondary" data-action="page-next" ${state.pageNo>=state.shipmentsPages?'disabled':''}>ถัดไป</button></div></div></section>`;
  }
  function statusClass(status) { const s=String(status||'').toLowerCase(); return /ตีกลับ|ยกเลิก|ผิดพลาด/.test(s)?'bad':/รอ|กำลัง/.test(s)?'warning':'good'; }

  function companiesView() {
    return `<div class="page-intro"><div><h2>ทะเบียนบริษัท / ลูกค้า</h2><p>ระบบรวมบริษัทชื่อซ้ำไว้ในกลุ่มเดียว แต่ประวัติและเลข EMS ยังคงแยกแต่ละครั้ง</p></div><div class="quick-actions"><button class="btn secondary" data-action="export">ส่งออก Excel</button></div></div>
      <section class="panel"><div class="panel-head"><div><h3>บริษัททั้งหมด</h3><p>เรียงตามจำนวนครั้งที่ส่งมากที่สุด</p></div><input id="company-search" class="input compact-search" placeholder="ค้นหาบริษัท…"></div>
      ${state.companies.length?`<div class="table-wrap"><table><thead><tr><th>บริษัท / ลูกค้า</th><th>จำนวนครั้งที่ส่ง</th><th>เลข EMS ที่มี</th><th>ยอดค่าส่งรวม</th><th>ส่งล่าสุด</th><th></th></tr></thead><tbody>${state.companies.map(c=>`<tr><td><strong>${esc(c.name)}</strong></td><td><span class="count-badge">${num(c.count)} ครั้ง</span></td><td>${num(c.trackings.length)} เลข</td><td class="amount">฿${money(c.total_cost)}</td><td>${dateLabel(c.last_sent)}</td><td><button class="btn small secondary" data-action="company-records" data-id="${c.id}">ดูประวัติ</button></td></tr>`).join('')}</tbody></table></div>`:empty('ยังไม่มีบริษัท','บริษัทจะถูกสร้างและรวมให้อัตโนมัติเมื่อบันทึกประวัติ EMS')}</section>`;
  }

  function importView() {
    const p = state.preview;
    return `<div class="page-intro"><div><h2>นำเข้าข้อมูลจากไฟล์</h2><p>อ่าน Excel, CSV, Word, PDF และรูปภาพ ก่อนยืนยันบันทึกจะมีหน้าตรวจสอบเสมอ</p></div></div>
      <section class="panel upload-panel"><div class="upload-zone"><div class="upload-icon">⇧</div><h3>เลือกไฟล์ EMS</h3><p>รองรับ XLSX, XLS, XLSM, CSV, DOCX, PDF, TXT, TSV, JPG, PNG, WEBP และ TIFF</p><label class="btn primary" for="import-file">เลือกไฟล์จากอุปกรณ์</label><input id="import-file" type="file" hidden accept=".xlsx,.xls,.xlsm,.csv,.docx,.pdf,.txt,.tsv,.png,.jpg,.jpeg,.webp,.bmp,.tif,.tiff"></div>
      <div class="info-row"><span>✓ อ่านได้ทุกชีตและทุกแถวที่รองรับ</span><span>✓ เก็บข้อความต้นฉบับ</span><span>✓ แจ้งเตือนเลข EMS ซ้ำ</span><span>✓ ไม่บันทึกโดยไม่ยืนยัน</span></div></section>
      ${p?previewMarkup(p):''}
      <section class="panel tips-panel"><h3>คำแนะนำเพื่อให้อ่านได้แม่นยำ</h3><p>หัวตารางที่แนะนำ: วันที่ส่ง | บริษัท/ลูกค้า | เลข EMS | ชื่อผู้รับ | เบอร์โทรผู้รับ | ค่าส่ง | หมายเหตุ หากเอกสารไม่มีหัวตาราง ระบบจะพยายามอนุมานจากรูปแบบข้อมูล แต่แสดงคำเตือนให้ตรวจสอบก่อนบันทึก</p><p>OCR ภาษาไทยต้องติดตั้ง Tesseract พร้อมภาษาไทยและอังกฤษบนเซิร์ฟเวอร์</p></section>`;
  }
  function previewMarkup(p) {
    const rows = [...(p.rows||[])];
    for (const u of (p.unclassified||[])) rows.push({company:'',date:'',tracking:'',recipient:'',cost:'',warnings:[u.reason||'จำแนกไม่ได้',u.raw_text||''],raw_text:u.raw_text||'',source_file:p.file_name,source_location:u.source_location||'',confidence:'low',_unclassified:true});
    return `<section class="panel preview-panel"><div class="panel-head"><div><h3>ตรวจสอบก่อนบันทึก</h3><p>ไฟล์: ${esc(p.file_name)} · พบ ${num(rows.length)} แถว</p></div><div class="preview-actions"><button class="btn quiet" data-action="clear-preview">ยกเลิก</button><button class="btn primary" data-action="confirm-import" ${rows.length?'':'disabled'}>ยืนยันบันทึก ${num(rows.length)} รายการ</button></div></div>
      <div class="preview-stats"><div><b>${num(p.rows?.length||0)}</b><small>อ่านข้อมูลได้</small></div><div><b>${num(p.unclassified?.length||0)}</b><small>รอตรวจสอบ</small></div><div><b>${num(p.ocr_pages?.length||0)}</b><small>หน้า OCR</small></div></div>
      ${p.errors?.length?`<div class="notice warning">${p.errors.map(esc).join('<br>')}</div>`:''}
      <div class="table-wrap"><table class="preview-table"><thead><tr><th>วันที่ส่ง</th><th>บริษัท / ลูกค้า</th><th>เลข EMS</th><th>ชื่อผู้รับ</th><th>ค่าส่ง</th><th>ความมั่นใจ</th><th>คำเตือน</th></tr></thead><tbody>${rows.slice(0,150).map((r,i)=>`<tr><td><input class="cell-edit" data-preview="${i}" data-field="date" value="${esc(r.date||'')}" placeholder="วันที่"></td><td><input class="cell-edit" data-preview="${i}" data-field="company" value="${esc(r.company||'')}" placeholder="บริษัท"></td><td><input class="cell-edit" data-preview="${i}" data-field="tracking" value="${esc(r.tracking||'')}" placeholder="เลข EMS"></td><td><input class="cell-edit" data-preview="${i}" data-field="recipient" value="${esc(r.recipient||'')}" placeholder="ผู้รับ"></td><td><input class="cell-edit narrow" data-preview="${i}" data-field="cost" value="${esc(r.cost??'')}" placeholder="บาท"></td><td><span class="pill ${r.confidence==='high'?'good':'warning'}">${esc(r.confidence||'low')}</span></td><td>${r.warnings?.length?`<span class="warning-text" title="${esc(r.warnings.join(' | '))}">${esc(r.warnings[0])}</span>`:'<span class="good-text">ปกติ</span>'}</td></tr>`).join('')}</tbody></table></div>${rows.length>150?`<p class="muted">แสดงตัวอย่าง 150 แถวแรก แต่ระบบจะบันทึกครบ ${num(rows.length)} แถว</p>`:''}</section>`;
  }

  function backupView() {
    const drive = state.driveStatus || {configured:false,message:'กำลังตรวจสอบ…'};
    return `<div class="page-intro"><div><h2>สำรองและกู้คืนข้อมูล</h2><p>สำรองข้อมูลออกเป็น JSON หรือส่งขึ้น Google Drive ของบริษัท</p></div></div>
      <div class="backup-grid"><section class="panel"><div class="panel-head"><div><h3>สำรองในเครื่อง</h3><p>ดาวน์โหลดไฟล์สำรองทั้งหมด</p></div><div class="backup-icon">⇩</div></div><p class="muted">ไฟล์ JSON เก็บประวัติ EMS และข้อมูลบริษัท สามารถนำกลับมา Restore ได้</p><a class="btn primary link-btn" href="/api/backup/export">ดาวน์โหลดไฟล์สำรอง JSON</a><label class="btn secondary file-label" for="restore-file">เลือกไฟล์เพื่อกู้คืน</label><input hidden id="restore-file" type="file" accept=".json,application/json"><small class="hint">การกู้คืนมีตัวเลือกว่าจะรวมกับข้อมูลเดิมหรือแทนที่ทั้งหมด</small></section>
      <section class="panel"><div class="panel-head"><div><h3>Google Drive Backup</h3><p>สำรองไฟล์รายวันและไฟล์ล่าสุด</p></div><div class="backup-icon drive">G</div></div><div class="drive-status ${drive.configured?'ready':'not-ready'}"><i></i><div><strong>${drive.configured?'เชื่อมต่อผ่าน Server แล้ว':'ยังไม่ได้ตั้งค่า Google Drive'}</strong><small>${esc(drive.message||'')}</small></div></div><p class="muted">ใช้ Google Service Account ที่ตั้งไว้ใน Environment Variables ของเซิร์ฟเวอร์ ข้อมูลรับรองจะไม่อยู่ในหน้าเว็บ</p><button class="btn primary" data-action="drive-backup" ${drive.configured?'':'disabled'}>สำรองขึ้น Google Drive ตอนนี้</button><button class="btn secondary" data-action="drive-list" ${drive.configured?'':'disabled'}>ดูไฟล์สำรองใน Drive</button>${state.driveBackups.length?`<div class="drive-files">${state.driveBackups.map(f=>`<div><span>${esc(f.name)}</span><small>${esc(f.modifiedTime||'')}</small><button class="btn small secondary" data-action="drive-restore" data-id="${esc(f.id)}">กู้คืน</button></div>`).join('')}</div>`:''}</section></div>
      <section class="panel safety-panel"><h3>ข้อควรทราบเรื่องข้อมูล</h3><ul><li>ข้อมูลหลักอยู่ในฐานข้อมูลฝั่งเซิร์ฟเวอร์ ไม่ได้อยู่ใน Browser ของแต่ละเครื่อง</li><li>ถ้า Deploy แบบ Container ควรใช้ PostgreSQL หรือ Persistent Disk เพื่อไม่ให้ SQLite หายเมื่อระบบถูกสร้างใหม่</li><li>ตั้งค่า ADMIN_USER และ ADMIN_PASSWORD เพื่อป้องกันบุคคลอื่นเปิดดูข้อมูล EMS</li><li>Google Drive backup เป็นไฟล์สำรอง ไม่ใช่การซิงก์ข้อมูลสดระหว่างเครื่อง</li></ul></section>`;
  }

  function modalMarkup() {
    if (!state.modal) return '';
    const r = state.modal.record || {};
    const mode = state.modal.mode;
    const fields = [
      ['date','วันที่ส่ง','date'], ['company','บริษัท / ลูกค้า','text'], ['tracking','เลข EMS / เลขติดตาม','text'], ['recipient','ชื่อผู้รับ','text'],
      ['recipient_phone','เบอร์โทรผู้รับ','text'], ['sender_phone','เบอร์โทรผู้ส่ง','text'], ['sender_address','ที่อยู่ผู้ส่ง','text'], ['recipient_address','ที่อยู่ผู้รับ','text'],
      ['cost','ค่าส่ง (บาท)','number'], ['service','ประเภทบริการ','text'], ['status','สถานะ','text'], ['reference','เลขอ้างอิง','text'], ['note','หมายเหตุ','text']
    ];
    return `<div class="modal-backdrop" data-action="modal-close"><section class="modal" role="dialog" aria-modal="true"><div class="modal-head"><div><span class="eyebrow">SHIPMENT RECORD</span><h2>${mode==='edit'?'แก้ไขรายการ EMS':'เพิ่มรายการ EMS'}</h2></div><button class="icon-btn" data-action="modal-close">×</button></div><form id="record-form" data-id="${r.id||''}"><div class="form-grid">${fields.map(([key,label,type])=>`<label class="field ${key.endsWith('address')||key==='note'?'span-2':''}"><span>${label}</span><input name="${key}" type="${type}" step="0.01" value="${esc(r[key]??'')}" ${key==='tracking'?'autocomplete="off"':''}></label>`).join('')}</div><div class="modal-foot"><button type="button" class="btn secondary" data-action="modal-close">ยกเลิก</button><button class="btn primary" type="submit">บันทึกข้อมูล</button></div></form></section></div>`;
  }

  function render() {
    let content = state.page==='dashboard'?dashboardView():state.page==='shipments'?shipmentView():state.page==='companies'?companiesView():state.page==='import'?importView():backupView();
    app.innerHTML = shell(content);
  }

  async function loadDashboard() { state.dashboard = await api('/api/dashboard'); }
  async function loadCompanies(q='') { const result=await api(`/api/companies${q?`?q=${encodeURIComponent(q)}`:''}`); state.companies=result.items||[]; }
  async function loadShipments() {
    const params=new URLSearchParams({q:state.query,page:String(state.pageNo),page_size:String(state.pageSize)});
    if(state.companyId)params.set('company_id',state.companyId);
    if(state.dateFrom)params.set('date_from',state.dateFrom);
    if(state.dateTo)params.set('date_to',state.dateTo);
    if(state.warningsOnly)params.set('warnings_only','true');
    const result=await api(`/api/shipments?${params}`); state.shipments=result.items||[]; state.shipmentsTotal=result.total||0;state.shipmentsPages=result.pages||1;
  }
  async function refresh() {
    if(state.page==='dashboard') await loadDashboard();
    if(state.page==='shipments'){await loadCompanies();await loadShipments();}
    if(state.page==='companies')await loadCompanies();
    if(state.page==='backup')state.driveStatus=await api('/api/drive/status');
    render();
  }
  async function go(page) { state.page=page; clearNotice(); if(page!=='shipments')state.companyId=''; await refresh(); }

  function downloadXlsx() {
    const params=new URLSearchParams();if(state.companyId)params.set('company_id',state.companyId);if(state.query)params.set('q',state.query);if(state.dateFrom)params.set('date_from',state.dateFrom);if(state.dateTo)params.set('date_to',state.dateTo);
    window.location.href='/api/export/xlsx'+(params.toString()?`?${params}`:'');
  }
  async function handleImport(file) {
    if(!file)return;
    state.busy=true;notify(`กำลังอ่านไฟล์ ${file.name}…`,'info');
    try { const form=new FormData();form.append('file',file);state.preview=await api('/api/import/preview',{method:'POST',body:form});state.page='import';notify(`อ่านไฟล์แล้ว พบ ${num(state.preview.total_rows)} แถว กรุณาตรวจสอบก่อนบันทึก`,'success'); }
    catch(e){notify(`นำเข้าไม่สำเร็จ: ${e.message}`,'error');}
    finally{state.busy=false;render();}
  }
  async function confirmImport() {
    if(!state.preview)return;
    const records=[...(state.preview.rows||[])];
    for(const u of (state.preview.unclassified||[])) records.push({date:'',company:'',tracking:'',note:u.raw_text||'',raw_text:u.raw_text||'',source_file:state.preview.file_name||'',source_location:u.source_location||'',warnings:[u.reason||'ยังจำแนกไม่ได้ เก็บข้อความต้นฉบับไว้'],confidence:'low'});
    if(!records.length){notify('ไม่พบข้อมูลสำหรับบันทึก','warning');return;}
    if(!confirm(`ยืนยันบันทึก ${records.length} รายการ? ข้อมูลจะถูกบันทึกลงฐานข้อมูลของระบบ`))return;
    try { const result=await api('/api/import/confirm',{method:'POST',body:JSON.stringify({records})});state.preview=null;state.page='shipments';state.query='';state.companyId='';await loadCompanies();await loadShipments();notify(`บันทึกสำเร็จ ${num(result.saved)} รายการ`);render(); }
    catch(e){notify(`บันทึกข้อมูลไม่สำเร็จ: ${e.message}`,'error');}
  }
  async function saveRecord(form) {
    const data=Object.fromEntries(new FormData(form).entries());
    const id=form.dataset.id;
    try { await api(id?`/api/shipments/${id}`:'/api/shipments',{method:id?'PUT':'POST',body:JSON.stringify(data)});state.modal=null;await loadDashboard();await loadCompanies();if(state.page==='shipments')await loadShipments();notify('บันทึกข้อมูล EMS แล้ว'); }
    catch(e){notify(`บันทึกไม่สำเร็จ: ${e.message}`,'error');}
  }

  app.addEventListener('click', async (event) => {
    const pageButton=event.target.closest('[data-page]');
    if(pageButton){await go(pageButton.dataset.page);return;}
    const target=event.target.closest('[data-action]');
    if(!target)return;
    const action=target.dataset.action;
    try {
      if(action==='dismiss'){clearNotice();render();}
      else if(action==='add'){state.modal={mode:'add',record:{date:today(),status:'ส่งแล้ว'}};render();}
      else if(action==='modal-close'){if(target===event.target||target.tagName==='BUTTON'){state.modal=null;render();}}
      else if(action==='print'){window.print();}
      else if(action==='export'){downloadXlsx();}
      else if(action==='filter'){
        state.query=document.getElementById('search')?.value||'';state.dateFrom=document.getElementById('date-from')?.value||'';state.dateTo=document.getElementById('date-to')?.value||'';state.companyId=document.getElementById('company-filter')?.value||'';state.warningsOnly=!!document.getElementById('warning-filter')?.checked;state.pageNo=1;await loadShipments();render();
      }
      else if(action==='reset-filter'){state.query='';state.dateFrom='';state.dateTo='';state.companyId='';state.warningsOnly=false;state.pageNo=1;await loadShipments();render();}
      else if(action==='page-prev' && state.pageNo>1){state.pageNo--;await loadShipments();render();}
      else if(action==='page-next' && state.pageNo<state.shipmentsPages){state.pageNo++;await loadShipments();render();}
      else if(action==='edit'){const record=await api(`/api/shipments/${target.dataset.id}`);state.modal={mode:'edit',record};render();}
      else if(action==='delete'){if(confirm('ยืนยันลบรายการ EMS นี้หรือไม่?')){await api(`/api/shipments/${target.dataset.id}`,{method:'DELETE'});await loadDashboard();await loadShipments();notify('ลบรายการแล้ว');}}
      else if(action==='company-records'){state.companyId=target.dataset.id;state.query='';state.page='shipments';await loadCompanies();await loadShipments();render();}
      else if(action==='clear-preview'){state.preview=null;clearNotice();render();}
      else if(action==='confirm-import'){await confirmImport();}
      else if(action==='drive-backup'){const result=await api('/api/drive/backup',{method:'POST'});notify(`สำรอง Google Drive สำเร็จ (${result.record_count} รายการ)`);}
      else if(action==='drive-list'){const result=await api('/api/drive/backups');state.driveBackups=result.items||[];render();}
      else if(action==='drive-restore'){if(confirm('ต้องการกู้คืนจากไฟล์นี้โดยรวมกับข้อมูลเดิมหรือไม่?')){const result=await api(`/api/drive/restore/${encodeURIComponent(target.dataset.id)}`,{method:'POST'});await loadDashboard();notify(`กู้คืนเพิ่ม ${result.restored} รายการ`);}}
    } catch(e){notify(e.message||'เกิดข้อผิดพลาด','error');}
  });

  app.addEventListener('submit', async (event) => {
    if(event.target.id==='record-form'){event.preventDefault();await saveRecord(event.target);render();}
  });
  app.addEventListener('change', async (event) => {
    if(event.target.id==='import-file')await handleImport(event.target.files?.[0]);
    if(event.target.id==='restore-file'){
      const file=event.target.files?.[0];if(!file)return;
      try{const backup=JSON.parse(await file.text());const replace=confirm('กด OK เพื่อแทนที่ข้อมูลเดิมทั้งหมด หรือ Cancel เพื่อรวมข้อมูลกับข้อมูลเดิม');if(replace&&!confirm('ยืนยันอีกครั้งว่าจะลบข้อมูลเดิมและแทนที่ด้วยไฟล์สำรอง?'))return;const result=await api('/api/backup/restore',{method:'POST',body:JSON.stringify({backup,replace})});await loadDashboard();notify(`กู้คืนสำเร็จ ${num(result.restored)} รายการ`);}
      catch(e){notify(`กู้คืนไม่สำเร็จ: ${e.message}`,'error');}
    }
    if(event.target.id==='company-search'){
      const result=await api(`/api/companies?q=${encodeURIComponent(event.target.value)}`);state.companies=result.items||[];render();
    }
  });
  app.addEventListener('input', (event) => {
    if(event.target.matches('[data-preview]')){
      const i=Number(event.target.dataset.preview),field=event.target.dataset.field;
      const record=state.preview?.rows?.[i];if(record)record[field]=event.target.value;
    }
  });

  async function init(){
    try{
      await api('/api/health');
      if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});
      await loadDashboard();await loadCompanies();render();
    }catch(e){app.innerHTML=`<div class="fatal"><div class="brand-mark">E</div><h1>เปิด EMS Management Pro ไม่สำเร็จ</h1><p>${esc(e.message)}</p><button class="btn primary" onclick="location.reload()">ลองใหม่</button><small>ถ้าเว็บไซต์ถามชื่อผู้ใช้และรหัสผ่าน ให้ใช้ ADMIN_USER และ ADMIN_PASSWORD ที่ผู้ดูแลระบบตั้งไว้</small></div>`;}
  }
  init();
})();
