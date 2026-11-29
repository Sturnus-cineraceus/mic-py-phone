document.getElementById('startBtn').addEventListener('click', startBypass);
document.getElementById('stopBtn').addEventListener('click', stopBypass);
document.getElementById('saveBtn').addEventListener('click', saveSettings);
document.getElementById('loadBtn').addEventListener('click', loadSettings);
document.getElementById('resetBtn').addEventListener('click', resetSettings);

// recording buttons
const recBtnEl = document.getElementById('recBtn');
const recStopBtnEl = document.getElementById('recStopBtn');
if(recBtnEl) recBtnEl.addEventListener('click', startRecording);
if(recStopBtnEl) recStopBtnEl.addEventListener('click', stopRecording);

// Bypass status element (updated on start/stop)
let statusEl = null;
function setupStatusElement(){
  statusEl = document.getElementById('bypassStatus');
  if(statusEl) statusEl.textContent = 'ステータス: 停止中';
}
if(document.readyState === 'loading'){
  document.addEventListener('DOMContentLoaded', setupStatusElement);
} else { setupStatusElement(); }

// Accordion toggle for audio console: collapsed by default
function setupAudioAccordion(){
  const toggle = document.getElementById('audioToggle');
  const panel = document.getElementById('audioControls');
  if(!toggle || !panel) return;
  const setState = (expanded)=>{
    toggle.setAttribute('aria-expanded', expanded ? 'true' : 'false');
    if(expanded){ panel.removeAttribute('hidden'); toggle.textContent = '音声コンソール ▾'; }
    else { panel.setAttribute('hidden',''); toggle.textContent = '音声コンソール ▸'; }
  };
  toggle.addEventListener('click', ()=>{ const expanded = toggle.getAttribute('aria-expanded') === 'true'; setState(!expanded); });
  // initialize collapsed
  setState(false);
}

// and feature modules are provided by files under `js/` and loaded before this script.
// We keep this file as the entry-point that wires UI events.

// Ensure status element is set up by the bypass module; if not, provide fallback initializer
if(typeof setupStatusElement === 'function'){
  try{ setupStatusElement(); }catch(e){}
}

// Ensure UI accordion is initialized
if(typeof setupAudioAccordion === 'function'){
  try{ setupAudioAccordion(); }catch(e){}
}

// Setup gain control UI and bind to backend
function setupGainControl(){
  const gainEl = document.getElementById('gainRange');
  const gainVal = document.getElementById('gainVal');
  if(!gainEl || !gainVal) return;

  const setUI = (v)=>{ gainEl.value = String(v); gainVal.textContent = `${v} dB`; };

  // initialize from backend if available
  (async ()=>{
    try{
      if(window.pywebview && window.pywebview.api && window.pywebview.api.get_gain_db){
        const resp = await window.pywebview.api.get_gain_db();
        if(!resp.error && typeof resp.gain_db !== 'undefined'){
          setUI(Number(resp.gain_db).toFixed(1));
        }
      }
    }catch(e){ /* ignore */ }
  })();

  gainEl.oninput = async (e)=>{
    const v = e.target.value;
    gainVal.textContent = `${v} dB`;
    try{
      if(window.pywebview && window.pywebview.api && window.pywebview.api.set_gain_db){
        await window.pywebview.api.set_gain_db(v);
      }
    }catch(err){ /* ignore */ }
  };
}
// also setup gain control once pywebview is ready
if(document.readyState === 'loading'){
  document.addEventListener('DOMContentLoaded', ()=>{
    if(window.pywebview){
      setupGainControl();
    } else {
      window.addEventListener('pywebviewready', setupGainControl);
    }
  });
} else {
  if(window.pywebview){
    setupGainControl();
  } else {
    window.addEventListener('pywebviewready', setupGainControl);
  }
}

// Setup noise gate UI and bind to backend
function setupGateControl(){
  const gateEnabled = document.getElementById('gateEnabled');
  const gateRange = document.getElementById('gateRange');
  const gateVal = document.getElementById('gateVal');
  if(!gateEnabled || !gateRange || !gateVal) return;

  const setUI = (s)=>{
    gateEnabled.checked = !!s.enabled;
    const p = toPercent01(s.strength ?? 0.5);
    gateRange.value = String(p);
    gateVal.textContent = strengthLabel(p);
  };

  (async ()=>{
    try{
      if(window.pywebview && window.pywebview.api && window.pywebview.api.get_easy_settings){
        const resp = await window.pywebview.api.get_easy_settings();
        if(!resp.error && resp.gate){ setUI(resp.gate); }
      } else if(window.pywebview && window.pywebview.api && window.pywebview.api.get_gate_settings){
        const resp = await window.pywebview.api.get_gate_settings();
        if(!resp.error){ setUI(resp); }
      }
    }catch(e){ /* ignore */ }
  })();

  gateEnabled.onchange = async (e)=>{
    try{ await window.pywebview.api.set_gate_enabled(e.target.checked); }catch(err){ /* ignore */ }
  };
  gateRange.oninput = async (e)=>{
    const v = e.target.value;
    gateVal.textContent = strengthLabel(v);
    try{ await window.pywebview.api.set_gate_strength(v); }catch(err){ /* ignore */ }
  };
}

// initialize gate controls like gain controls
if(document.readyState === 'loading'){
  document.addEventListener('DOMContentLoaded', ()=>{
    if(window.pywebview){ setupGateControl(); } else { window.addEventListener('pywebviewready', setupGateControl); }
  });
} else {
  if(window.pywebview){ setupGateControl(); } else { window.addEventListener('pywebviewready', setupGateControl); }
}

// Setup HPF control UI and bind to backend
function setupHPFControl(){
  const hpfEnabled = document.getElementById('hpfEnabled');
  const hpfCutoff = document.getElementById('hpfCutoff');
  const hpfVal = document.getElementById('hpfVal');
  if(!hpfEnabled || !hpfCutoff || !hpfVal) return;

  const setUI = (s)=>{
    hpfEnabled.checked = !!s.enabled;
    const p = toPercent01(s.strength ?? 0.5);
    hpfCutoff.value = String(p);
    hpfVal.textContent = strengthLabel(p);
  };

  (async ()=>{
    try{
      if(window.pywebview && window.pywebview.api && window.pywebview.api.get_easy_settings){
        const resp = await window.pywebview.api.get_easy_settings();
        if(!resp.error && resp.hpf){ setUI(resp.hpf); }
      }
    }catch(e){ /* ignore */ }
  })();

  hpfEnabled.onchange = async (e)=>{ try{ await window.pywebview.api.set_hpf_enabled(e.target.checked); }catch(err){} };
  hpfCutoff.oninput = async (e)=>{ const v = e.target.value; hpfVal.textContent = strengthLabel(v); try{ await window.pywebview.api.set_hpf_strength(v); }catch(err){} };
}

// initialize HPF controls like others
if(document.readyState === 'loading'){
  document.addEventListener('DOMContentLoaded', ()=>{
    if(window.pywebview){ setupHPFControl(); } else { window.addEventListener('pywebviewready', setupHPFControl); }
  });
} else {
  if(window.pywebview){ setupHPFControl(); } else { window.addEventListener('pywebviewready', setupHPFControl); }
}

// Setup Noise Reduction (noisereduce) UI and bind to backend
function setupNRControl(){
  const nrEnabled = document.getElementById('nrEnabled');
  const nrStrength = document.getElementById('nrStrength');
  const nrStrengthVal = document.getElementById('nrStrengthVal');
  if(!nrEnabled) return;

  const setUI = (s)=>{
    nrEnabled.checked = !!s.enabled;
    if(nrStrength && typeof s.strength !== 'undefined'){
      const p = toPercent01(s.strength);
      nrStrength.value = String(p);
      if(nrStrengthVal) nrStrengthVal.textContent = strengthLabel(p);
    }
  };

  (async ()=>{
    try{
      if(window.pywebview && window.pywebview.api && window.pywebview.api.get_nr_settings){
        const resp = await window.pywebview.api.get_nr_settings();
        if(!resp.error){ setUI(resp); }
      }
    }catch(e){ /* ignore */ }
  })();

  nrEnabled.onchange = async (e)=>{ try{ await window.pywebview.api.set_nr_enabled(e.target.checked); }catch(err){} };
  if(nrStrength){
    nrStrength.oninput = async (e)=>{
      const v = e.target.value;
      if(nrStrengthVal) nrStrengthVal.textContent = strengthLabel(v);
      try{ await window.pywebview.api.set_nr_strength(v); }catch(err){}
    };
  }
}

// initialize NR control
if(document.readyState === 'loading'){
  document.addEventListener('DOMContentLoaded', ()=>{
    if(window.pywebview){ setupNRControl(); } else { window.addEventListener('pywebviewready', setupNRControl); }
  });
} else {
  if(window.pywebview){ setupNRControl(); } else { window.addEventListener('pywebviewready', setupNRControl); }
}

// Setup compressor UI and bind to backend
function setupCompressorControl(){
  const compEnabled = document.getElementById('compEnabled');
  const compRatio = document.getElementById('compRatio');
  const compRatioVal = document.getElementById('compRatioVal');
  if(!compEnabled || !compRatio) return;

  const setUI = (s)=>{
    compEnabled.checked = !!s.enabled;
    const p = toPercent01(s.strength ?? 0.5);
    compRatio.value = String(p);
    if(compRatioVal) compRatioVal.textContent = strengthLabel(p);
  };

  (async ()=>{
    try{
      if(window.pywebview && window.pywebview.api && window.pywebview.api.get_easy_settings){
        const resp = await window.pywebview.api.get_easy_settings();
        if(!resp.error && resp.compressor){ setUI(resp.compressor); }
      }
    }catch(e){ /* ignore */ }
  })();

  compEnabled.onchange = async (e)=>{ try{ await window.pywebview.api.set_compressor_enabled(e.target.checked); }catch(err){} };
  compRatio.oninput = async (e)=>{
    const v = e.target.value;
    if(compRatioVal) compRatioVal.textContent = strengthLabel(v);
    try{ await window.pywebview.api.set_compressor_strength(v); }catch(err){}
  };
}

// initialize compressor control
if(document.readyState === 'loading'){
  document.addEventListener('DOMContentLoaded', ()=>{
    if(window.pywebview){ setupCompressorControl(); } else { window.addEventListener('pywebviewready', setupCompressorControl); }
  });
} else {
  if(window.pywebview){ setupCompressorControl(); } else { window.addEventListener('pywebviewready', setupCompressorControl); }
}

// Setup final noise adjustment (post-gain de-hiss) UI and bind to backend
function setupFinalNoiseControl(){
  const dehissEnabled = document.getElementById('dehissEnabled');
  const dehissStrength = document.getElementById('dehissStrength');
  const dehissVal = document.getElementById('dehissVal');
  if(!dehissEnabled || !dehissStrength || !dehissVal) return;

  const setUI = (s)=>{
    dehissEnabled.checked = !!s.enabled;
    const p = toPercent01(s.strength ?? 0.5);
    dehissStrength.value = String(p);
    dehissVal.textContent = strengthLabel(p);
  };

  (async ()=>{
    try{
      if(window.pywebview && window.pywebview.api && window.pywebview.api.get_final_noise_settings){
        const resp = await window.pywebview.api.get_final_noise_settings();
        if(!resp.error){ setUI(resp); }
      } else if(window.pywebview && window.pywebview.api && window.pywebview.api.get_easy_settings){
        const resp = await window.pywebview.api.get_easy_settings();
        if(!resp.error && resp.final_noise){ setUI(resp.final_noise); }
      }
    }catch(e){ /* ignore */ }
  })();

  dehissEnabled.onchange = async (e)=>{
    try{ await window.pywebview.api.set_final_noise_enabled(e.target.checked); }catch(err){}
  };
  dehissStrength.oninput = async (e)=>{
    const v = e.target.value;
    dehissVal.textContent = strengthLabel(v);
    try{ await window.pywebview.api.set_final_noise_strength(v); }catch(err){}
  };
}

// initialize final noise adjustment control
if(document.readyState === 'loading'){
  document.addEventListener('DOMContentLoaded', ()=>{
    if(window.pywebview){ setupFinalNoiseControl(); } else { window.addEventListener('pywebviewready', setupFinalNoiseControl); }
  });
} else {
  if(window.pywebview){ setupFinalNoiseControl(); } else { window.addEventListener('pywebviewready', setupFinalNoiseControl); }
}

// Re-initialize all controls from backend state (used after load/reset)
async function refreshAllControls(){
  try{
    // gain
    if(window.pywebview && window.pywebview.api && window.pywebview.api.get_gain_db){
      const resp = await window.pywebview.api.get_gain_db();
      if(!resp.error && typeof resp.gain_db !== 'undefined'){
        const gainEl = document.getElementById('gainRange');
        const gainValEl = document.getElementById('gainVal');
        if(gainEl && gainValEl){
          const v = Number(resp.gain_db).toFixed(1);
          gainEl.value = String(v);
          gainValEl.textContent = `${v} dB`;
        }
      }
    }
    // gate, hpf, compressor, dehiss, nr
    if(window.pywebview && window.pywebview.api && window.pywebview.api.get_easy_settings){
      const resp = await window.pywebview.api.get_easy_settings();
      if(!resp.error){
        if(resp.gate){
          const gateEnabled = document.getElementById('gateEnabled');
          const gateRange = document.getElementById('gateRange');
          const gateVal = document.getElementById('gateVal');
          if(gateEnabled) gateEnabled.checked = !!resp.gate.enabled;
          if(gateRange && gateVal){
            const p = toPercent01(resp.gate.strength ?? 0.5);
            gateRange.value = String(p);
            gateVal.textContent = strengthLabel(p);
          }
        }
        if(resp.hpf){
          const hpfEnabled = document.getElementById('hpfEnabled');
          const hpfCutoff = document.getElementById('hpfCutoff');
          const hpfVal = document.getElementById('hpfVal');
          if(hpfEnabled) hpfEnabled.checked = !!resp.hpf.enabled;
          if(hpfCutoff && hpfVal){
            const p = toPercent01(resp.hpf.strength ?? 0.5);
            hpfCutoff.value = String(p);
            hpfVal.textContent = strengthLabel(p);
          }
        }
        if(resp.compressor){
          const compEnabled = document.getElementById('compEnabled');
          const compRatio = document.getElementById('compRatio');
          const compRatioVal = document.getElementById('compRatioVal');
          if(compEnabled) compEnabled.checked = !!resp.compressor.enabled;
          if(compRatio && compRatioVal){
            const p = toPercent01(resp.compressor.strength ?? 0.5);
            compRatio.value = String(p);
            compRatioVal.textContent = strengthLabel(p);
          }
        }
        if(resp.final_noise){
          const dehissEnabled = document.getElementById('dehissEnabled');
          const dehissStrength = document.getElementById('dehissStrength');
          const dehissVal = document.getElementById('dehissVal');
          if(dehissEnabled) dehissEnabled.checked = !!resp.final_noise.enabled;
          if(dehissStrength && dehissVal){
            const p = toPercent01(resp.final_noise.strength ?? 0.5);
            dehissStrength.value = String(p);
            dehissVal.textContent = strengthLabel(p);
          }
        }
      }
    }
    if(window.pywebview && window.pywebview.api && window.pywebview.api.get_nr_settings){
      const resp = await window.pywebview.api.get_nr_settings();
      if(!resp.error){
        const nrEnabled = document.getElementById('nrEnabled');
        const nrStrength = document.getElementById('nrStrength');
        const nrStrengthVal = document.getElementById('nrStrengthVal');
        if(nrEnabled) nrEnabled.checked = !!resp.enabled;
        if(nrStrength && typeof resp.strength !== 'undefined'){
          const p = toPercent01(resp.strength);
          nrStrength.value = String(p);
          if(nrStrengthVal) nrStrengthVal.textContent = strengthLabel(p);
        }
      }
    }
    // sync device selection
    if(window.pywebview && window.pywebview.api && window.pywebview.api.get_selected_devices){
      const resp = await window.pywebview.api.get_selected_devices();
      if(!resp.error){
        const inputSelect = document.getElementById('inputSelect');
        const outputSelect = document.getElementById('outputSelect');
        if(inputSelect && resp.input !== null && resp.input !== undefined){
          const opt = inputSelect.querySelector(`option[value="${resp.input}"]`);
          if(opt) opt.selected = true;
        }
        if(outputSelect && resp.output !== null && resp.output !== undefined){
          const opt2 = outputSelect.querySelector(`option[value="${resp.output}"]`);
          if(opt2) opt2.selected = true;
        }
      }
    }
  }catch(e){ /* ignore refresh errors */ }
}

// Level meters: poll backend for recent RMS levels and update bars
function setupLevelMeters(){
  const inBar = document.getElementById('inputLevelBar');
  const outBar = document.getElementById('outputLevelBar');
  if(!inBar || !outBar) return;

  const update = async ()=>{
    try{
      if(window.pywebview && window.pywebview.api && window.pywebview.api.get_levels){
        const resp = await window.pywebview.api.get_levels();
        if(!resp.error){
          // convert dB (resp.input_db) to 0..100% for UI. -60dB -> 0%, 0dB -> 100%
          const mapDbToPct = (db)=>{
            const v = Number(db);
            if(Number.isNaN(v)) return 0;
            const pct = Math.max(0, Math.min(100, Math.round((v + 60) * (100/60))));
            return pct;
          };
          const inPct = mapDbToPct(resp.input_db);
          const outPct = mapDbToPct(resp.output_db);
          inBar.style.width = `${inPct}%`;
          outBar.style.width = `${outPct}%`;
        }
      }
    }catch(e){ /* ignore */ }
  };

  // run regularly
  setInterval(update, 150);
}

// init meters when ready
if(document.readyState === 'loading'){
  document.addEventListener('DOMContentLoaded', ()=>{ if(window.pywebview){ setupLevelMeters(); } else { window.addEventListener('pywebviewready', setupLevelMeters); } });
} else {
  if(window.pywebview){ setupLevelMeters(); } else { window.addEventListener('pywebviewready', setupLevelMeters); }
}

async function saveSettings(){
  try{
    const resp = await window.pywebview.api.save_settings();
    if(resp.error){
      showToast('設定の保存に失敗しました。', 'error');
    } else {
      // Do NOT show file paths in UI. Show a transient toast instead.
      showToast('設定を保存しました。', 'success');
    }
  }catch(e){ showToast('設定の保存に失敗しました。', 'error'); }
}

async function loadSettings(){
  try{
    const resp = await window.pywebview.api.load_settings();
    if(resp.error){
      showToast('設定読み込み失敗: ' + resp.error, 'error');
    } else {
      await refreshAllControls();
      showToast('設定を読み込みました。');
    }
  }catch(e){ showToast('設定読み込み失敗: ' + e, 'error'); }
}

async function resetSettings(){
  try{
    const resp = await window.pywebview.api.reset_settings();
    if(resp.error){
      showToast('デフォルトリセット失敗: ' + resp.error, 'error');
    } else {
      await refreshAllControls();
      showToast('デフォルト設定に戻しました。');
    }
  }catch(e){ showToast('デフォルトリセット失敗: ' + e, 'error'); }
}
