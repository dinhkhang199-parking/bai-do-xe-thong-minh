/* global $, api, money, openTicketPass, ticketPassGeneration */
/* exported showDisplayPairing, bindLaneDisplay */
'use strict';

async function showDisplayPairing() {
  const panel = $('#display-pair-info');
  if (!panel.hidden) {
    panel.hidden = true;
    panel.replaceChildren();
    return;
  }
  panel.hidden = false;
  panel.textContent = 'Đang lấy mã ghép…';
  try {
    const pair = await api('/lane-display/pair');
    if (panel.hidden) return;
    const image = document.createElement('img');
    image.alt = 'Mã ghép điện thoại với màn hình thu phí';
    image.width = 200;
    image.src = pair.qr_image;
    const note = document.createElement('p');
    note.textContent =
      'Dùng điện thoại 2 cùng Wi-Fi quét mã này một lần, rồi đặt màn hình hướng về khách.';
    panel.replaceChildren(note, image);
  } catch (error) {
    panel.textContent = error.message;
  }
}

function bindLaneDisplay(ticketId, generation) {
  const path = '/tickets/' + encodeURIComponent(ticketId) + '/lane-display';
  const method = $('#payment-method'),
    panel = $('#lane-transfer-panel');
  const message = $('#lane-transfer-note'),
    simulate = $('#lane-simulate'),
    stop = $('#lane-stop'),
    retry = $('#lane-retry');
  let code = '',
    timer;
  const active = () =>
    generation === ticketPassGeneration && $('#ticket-dialog').open && method.value === 'display';
  function idle(text) {
    method.disabled = false;
    message.textContent = text;
    simulate.hidden = stop.hidden = true;
    retry.hidden = false;
  }
  async function refresh() {
    if (!active()) return;
    try {
      const data = await api(path);
      if (!active()) return;
      if (data.state === 'paid') {
        await openTicketPass(ticketId);
        return;
      }
      if (data.state !== 'pending' || data.code !== code) {
        await openTicketPass(ticketId);
        return;
      }
      message.textContent = 'Đang hiển thị ' + money(data.amount) + ' · ' + data.code;
    } catch (error) {
      if (active()) message.textContent = error.message;
    }
    if (active()) timer = setTimeout(refresh, 1200);
  }
  async function select() {
    clearTimeout(timer);
    panel.hidden = false;
    method.disabled = true;
    simulate.hidden = stop.hidden = retry.hidden = true;
    message.textContent = 'Đang gửi mã theo phí của vé…';
    try {
      const data = await api(path, { method: 'POST' });
      if (!active()) return;
      if (data.state !== 'pending') {
        await openTicketPass(ticketId);
        return;
      }
      code = data.code;
      message.textContent = 'Đang hiển thị ' + money(data.amount) + ' · ' + code;
      simulate.hidden = !data.demo;
      stop.hidden = false;
      timer = setTimeout(refresh, 1200);
    } catch (error) {
      if (active()) idle(error.message);
    }
  }
  async function action(name) {
    clearTimeout(timer);
    simulate.disabled = stop.disabled = true;
    try {
      await api(path + '/' + name, { method: 'POST', body: new URLSearchParams({ code }) });
      if (active()) await openTicketPass(ticketId);
    } catch (error) {
      if (active()) {
        message.textContent = error.message;
        timer = setTimeout(refresh, 1200);
      }
    } finally {
      simulate.disabled = stop.disabled = false;
    }
  }
  simulate.addEventListener('click', () => action('simulate'));
  stop.addEventListener('click', () => action('stop'));
  retry.addEventListener('click', select);
  return {
    select,
    hide() {
      clearTimeout(timer);
      panel.hidden = true;
    },
  };
}
