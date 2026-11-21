/* global $, api, esc, formatTime, money, openTicketPass, state, ticketAction, toast */
/* exported correctionMarkup, bindCorrections, correctionQueue */
'use strict';

const correctionKinds = {
  void_cash: 'Hủy ghi thu nhầm (chưa nhận tiền)',
  refund_cash: 'Hoàn tiền đã nhận',
  departure: 'Đính chính xe ra nhầm',
};
const correctionStates = {
  PENDING: 'Chờ quản lý duyệt',
  AUTHORIZED: 'Đã duyệt · Chờ chi tiền',
  REJECTED: 'Đã từ chối',
  DONE: 'Đã xử lý',
};

function correctionQueue(rows) {
  if (!rows?.length) return '';
  return `<section class="card"><h3>Đính chính đang chờ (${rows.length})</h3>${rows
    .map(
      (c) =>
        `<p>${esc(c.plate_entry)} · ${esc(correctionKinds[c.kind])} · ${esc(correctionStates[c.status])} ${ticketAction(c.ticket_id, 'Xem hồ sơ đính chính')}</p>`,
    )
    .join('')}</section>`;
}

function correctionMarkup(t, f) {
  const ctx = t.corrections,
    rows = ctx.cases;
  const open = rows.find((c) => ['PENDING', 'AUTHORIZED'].includes(c.status));
  const choices = [];
  if (f.state === 'paid' && f.receipt.method === 'cash' && f.receipt.amount > 0) {
    if (t.status === 'EXIT_APPROVED') choices.push('void_cash');
    choices.push('refund_cash');
  }
  if (t.status === 'COMPLETED' && t.departed_at && ctx.departure_event && f.state !== 'refunded')
    choices.push('departure');
  const history = rows
    .map((c) => {
      const r = c.receipt;
      return `<article><strong>#${esc(c.id)} · ${esc(correctionKinds[c.kind])} · ${esc(correctionStates[c.status])}</strong>
      <p>${esc(c.opened_by)} · ${formatTime(c.opened_at)} · ${esc(c.reason)}</p>
      <p>${c.kind === 'departure' ? 'Lần ghi xe ra' : 'Phiếu gốc'} ${esc(c.source_key)}${c.source_shift ? ' · Ca ' + esc(c.source_shift) : ''}${c.original_departure ? ' · Xe ra đã ghi ' + formatTime(c.original_departure) : ''}</p>
      ${r ? `<p>Phiếu ${esc(r.receipt_id)} · Thu ${money(r.amount)} · Khách đưa ${money(r.received_amount)} · Thối ${money(r.change_amount)} · ${esc(r.paid_by)} · ${formatTime(r.paid_at)}</p>` : ''}
      ${c.decided_by ? `<p>${esc(c.decided_by)} · ${formatTime(c.decided_at)} · ${esc(c.decision)}</p>` : ''}
      ${c.applied_by ? `<p>Thực hiện: ${esc(c.applied_by)} · ${formatTime(c.applied_at)}${c.applied_shift ? ' · Ca ' + esc(c.applied_shift) : ''}${c.payout_note ? ' · ' + esc(c.payout_note) : ''}</p>` : ''}</article>`;
    })
    .join('');
  const actions = open
    ? open.status === 'PENDING' && state.user.role === 'admin'
      ? '<button name="action" value="approve" class="btn btn-primary">Duyệt hồ sơ</button><button name="action" value="reject" class="btn btn-soft">Từ chối hồ sơ</button>'
      : open.status === 'AUTHORIZED' && ctx.drawer?.cashier === state.user.username
        ? '<button name="action" value="payout" class="btn btn-primary">Xác nhận đã trả tiền khách</button>'
        : ''
    : choices.length
      ? '<button name="action" value="request" class="btn btn-soft">Gửi hồ sơ</button>'
      : '';
  if (!history && !actions) return '';
  return `<details id="ticket-corrections" class="payment-setup" ${open ? 'open' : ''}><summary>Đính chính và chứng từ (${rows.length})</summary>${history}
    ${open?.status === 'AUTHORIZED' ? `<p>Hoàn ${money(open.amount)} · ${ctx.drawer ? 'Người giữ quỹ: ' + esc(ctx.drawer.cashier) + ' · Ca ' + esc(ctx.drawer.id) : 'Cần nhận ca trước khi chi hoàn.'}</p>` : ''}
    ${
      actions
        ? `<form id="correction-form" class="form-row vertical no-print">${open ? '' : `<label>Nghiệp vụ<select name="kind">${choices.map((k) => `<option value="${k}">${esc(correctionKinds[k])}</option>`).join('')}</select></label>`}
    <label>Lý do hoặc căn cứ<input name="note" required maxlength="500"></label>${actions}</form>`
        : ''
    }
    <p role="alert" id="correction-error"></p><button type="button" id="correction-refresh" class="btn btn-soft">Tải lại vé và hồ sơ</button></details>`;
}

function bindCorrections(t, f) {
  const refresh = () => openTicketPass(t.ticket_id);
  $('#correction-refresh')?.addEventListener('click', refresh);
  const requestId = crypto.randomUUID();
  $('#correction-form')?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const form = ev.currentTarget;
    if (form.dataset.busy === '1') return;
    const action = ev.submitter?.value;
    if (!action) return;
    const creating = action === 'request',
      kind = form.elements.kind?.value;
    const ctx = t.corrections,
      current = ctx.cases.find((c) => ['PENDING', 'AUTHORIZED'].includes(c.status));
    const fields = { note: form.elements.note.value };
    const url = creating
      ? '/demo/tickets/' + encodeURIComponent(t.ticket_id) + '/corrections'
      : '/demo/corrections/' + current.id + '/action';
    if (creating)
      Object.assign(fields, {
        kind,
        request_id: requestId,
        source_key: kind === 'departure' ? ctx.departure_event : f.receipt.receipt_id,
      });
    else fields.action = action;
    if (action === 'payout') fields.shift_id = ctx.drawer.id;
    form.dataset.busy = '1';
    const buttons = [...form.querySelectorAll('button')];
    buttons.forEach((b) => (b.disabled = true));
    try {
      await api(url, { method: 'POST', body: new URLSearchParams(fields) });
      if (form.isConnected) await refresh();
    } catch (error) {
      if (!form.isConnected) return;
      if (error.uncertainWrite) {
        toast('Đang kiểm tra lại hồ sơ và chứng từ.');
        await refresh();
        return;
      }
      $('#correction-error').textContent = error.message;
      form.dataset.busy = '';
      buttons.forEach((b) => (b.disabled = false));
    }
  });
}
