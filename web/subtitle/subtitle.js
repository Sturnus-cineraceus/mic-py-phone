const caption = document.getElementById('caption');
const stream = new EventSource('/events');
let expiry;
function clearCaption() {
  clearTimeout(expiry);
  caption.textContent = '';
}
stream.onerror = clearCaption;
stream.onmessage = event => {
  const {text, remaining_ms, style} = JSON.parse(event.data);
  clearCaption();
  document.body.style.justifyContent = {left:'flex-start', center:'center', right:'flex-end'}[style.align];
  Object.assign(caption.style, {
    fontFamily: style.font, fontSize: style.size + 'px', color: style.color,
    webkitTextStroke: (2 * style.width) + 'px ' + style.outline,
    backgroundColor: style.background + Math.round(style.opacity * 2.55).toString(16).padStart(2, '0'),
    textAlign: style.align,
  });
  caption.textContent = text;
  if (text) expiry = setTimeout(clearCaption, remaining_ms);
};
