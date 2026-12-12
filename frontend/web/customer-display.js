'use strict';

(() => {
  const key = 'parking-display-key';
  const token = location.hash.slice(1) || localStorage.getItem(key);
  if (location.hash) {
    localStorage.setItem(key, token);
    history.replaceState(null, '', location.pathname);
  }
  const status = document.querySelector('#status');
  const qr = document.querySelector('#qr');
  const amount = document.querySelector('#amount');
  const detail = document.querySelector('#detail');
  const mode = document.querySelector('#mode');
  const currency = new Intl.NumberFormat('vi-VN', { style: 'currency', currency: 'VND' });
  let timer, controller;
  function blank(message) {
    qr.hidden = true;
    qr.removeAttribute('src');
    amount.textContent = '';
    detail.textContent = '';
    mode.hidden = true;
    status.textContent = message;
  }
  function paint(order) {
    if (order.state === 'idle') return blank('Đang chờ lượt thanh toán');
    if (order.state === 'paid') {
      blank('Đã thanh toán');
    } else {
      status.textContent = order.demo ? 'Quét mã mô phỏng' : 'Quét mã để thanh toán';
      if (qr.getAttribute('src') !== order.qr_image) qr.src = order.qr_image;
      qr.hidden = false;
      detail.textContent = order.recipient + ' · ' + order.code;
    }
    mode.hidden = !order.demo;
    amount.textContent = currency.format(order.amount);
  }
  async function poll() {
    clearTimeout(timer);
    controller?.abort();
    if (document.hidden || !token)
      return blank(token ? 'Đang chờ kết nối' : 'Quét mã ghép màn hình tại quầy');
    const request = new AbortController();
    controller = request;
    const timeout = setTimeout(() => request.abort(), 3000);
    try {
      const response = await fetch('/state', {
        cache: 'no-store',
        signal: request.signal,
        headers: { Authorization: 'Bearer ' + token },
      });
      if (controller !== request || document.hidden) return;
      if (response.status === 403) return blank('Quét lại mã ghép màn hình tại quầy');
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (request === controller && !document.hidden) paint(data);
    } catch {
      if (request === controller) blank('Mất kết nối với quầy');
    } finally {
      clearTimeout(timeout);
      if (request === controller && !document.hidden) timer = setTimeout(poll, 900);
    }
  }
  window.addEventListener('offline', () => {
    controller?.abort();
    blank('Mất kết nối với quầy');
  });
  document.addEventListener('visibilitychange', poll);
  window.addEventListener('pageshow', poll);
  window.addEventListener('pagehide', () => {
    clearTimeout(timer);
    controller?.abort();
    controller = null;
    blank('Đang chờ kết nối');
  });
  poll();
})();
