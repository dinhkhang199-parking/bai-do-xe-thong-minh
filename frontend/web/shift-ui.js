/* global $, api, esc, formatTime, money, previewCleanups, showView, state, ticketAction, toast */
/* exported renderShiftHandover */
'use strict';

function shiftQueue(rows, live) {
  if (!rows.length) return '<p>Không có xe đã thu tiền đang chờ ra.</p>';
  return `<div class="table-wrap"><table><thead><tr><th>Biển số / vé</th><th>Phiếu thu</th><th>Người thu</th><th>Giờ thu</th><th>Số tiền</th>${live ? '<th>Thao tác</th>' : ''}</tr></thead><tbody>${rows.map((r) => `<tr><td>${esc(r.plate_entry)}<small class="payment-ticket-id">${esc(r.ticket_id)}</small></td><td>${esc(r.receipt_id)}</td><td>${esc(r.paid_by)}</td><td>${formatTime(r.paid_at)}</td><td>${money(r.amount)}</td>${live ? '<td>' + ticketAction(r.ticket_id, 'Mở vé đã thu') + '</td>' : ''}</tr>`).join('')}</tbody></table></div>`;
}

function shiftDisputes(s) {
  return (s.disputes || [])
    .map(
      (d) =>
        `<p>Biên bản #${esc(d.id)} · Người giao ${money(s.counted_cash)} · ${esc(d.reported_by)} đếm ${money(d.reported_cash)} lúc ${formatTime(d.reported_at)} (lệch ${money(d.reported_cash - s.counted_cash)}) · ${esc(d.reason)}<br>${d.resolved_at ? (d.outcome === 'reject' ? 'Từ chối · Đếm lại' : 'Duyệt nhận ' + money(d.final_cash)) + ' · ' + esc(d.resolved_by) + ' · ' + formatTime(d.resolved_at) + ' · ' + esc(d.decision) : 'Chờ quản lý kiểm quỹ'}</p>`,
    )
    .join('');
}

function shiftAdjustments(s) {
  return `Hủy ghi thu trong ca ${money(s.voided || 0)} · Hủy sau chốt ${money(s.voided_after_close || 0)} · Đã chi hoàn ${money(s.refunded || 0)} · Lượt ra đã đính chính ${s.corrected_exits || 0}`;
}

function shiftHistory(shifts) {
  return shifts
    .filter((s) => s.closed_at)
    .map(
      (
        s,
      ) => `<details class="payment-setup"><summary>Ca ${s.id} · ${esc(s.cashier)} · chốt lúc ${formatTime(s.closed_at)}</summary>
    <p>Quỹ đầu ca ${money(s.opening_cash)} · Thu tiền mặt ${money(s.cash)} · Chuyển khoản ${money(s.transfer)} · ${s.receipts} phiếu · ${s.departures} lượt xe ra</p>
    <p>Quỹ dự kiến ${money(s.expected_cash)} · Đếm thực tế ${money(s.counted_cash)} · Chênh lệch ${money(s.counted_cash - s.expected_cash)} ${esc(s.difference_note || '')}</p>
    <p>${shiftAdjustments(s)}</p>${s.totals_at_close ? `<p>Lúc ký chốt: ${s.totals_at_close.departures} lượt ra · ${s.totals_at_close.receipts} phiếu · Quỹ dự kiến ${money(s.totals_at_close.expected_cash)}</p>` : ''}${shiftDisputes(s)}
    <p>Người nhận: ${s.received_by ? esc(s.received_by) + ' · ' + formatTime(s.received_at) : 'Chờ nhận bàn giao'}</p>
    <p>Xe đã thu tiền còn chờ tại thời điểm chốt</p>${shiftQueue(s.waiting_at_close, false)}</details>`,
    )
    .join('');
}

async function renderShiftHandover() {
  const version = state.viewVersion;
  const { shifts, waiting } = await api('/demo/shifts');
  if (state.viewVersion !== version) return;
  const last = shifts[0],
    current = last && !last.closed_at ? last : null;
  const owner = current?.cashier === state.user.username;
  const input =
    '<label>Tiền mặt đếm thực tế (đ)<input name="cash" type="number" min="0" step="1" required /></label>';
  const pendingDispute = last?.disputes?.find((d) => !d.resolved_at);
  const agreed =
    last?.disputes?.find((d) => d.outcome === 'approve')?.final_cash ?? last?.counted_cash;
  const form =
    pendingDispute && !current
      ? state.user.role === 'admin'
        ? `<form id="drawer-form" class="form-row payments-filters"><label>Tiền quản lý xác minh (đ)<input name="cash" type="number" step="1" min="0"></label><label>Căn cứ kiểm quỹ<input name="note" required maxlength="500"></label><button value="approve" class="btn btn-primary">Duyệt số kiểm đếm</button><button value="reject" class="btn btn-soft">Từ chối và yêu cầu đếm lại</button></form>`
        : ''
      : current
        ? owner
          ? `<form id="drawer-form" class="form-row payments-filters">${input}<label>Ghi chú nếu chênh lệch<input name="note" maxlength="500" /></label><button class="btn btn-primary">Chốt và bàn giao</button></form>`
          : ''
        : `<form id="drawer-form" class="form-row payments-filters">${input}${last ? '<label>Lý do nếu đếm lệch<input name="note" maxlength="500"></label>' : ''}<button class="btn btn-primary">${last ? 'Xác nhận nhận bàn giao' : 'Mở ca đầu tiên'}</button>${last ? '<button value="dispute" class="btn btn-soft">Báo chênh lệch quỹ</button>' : ''}</form>`;
  $('#view-content').innerHTML =
    `<section class="card payments-page"><div class="card-heading"><h3>${current ? 'Ca ' + current.id + ' · ' + esc(current.cashier) : 'Nhận quỹ đầu ca'}</h3><button type="button" class="btn btn-soft" id="shift-refresh">Tải lại</button></div>
    ${
      current
        ? `<p>Nhận ca lúc ${formatTime(current.opened_at)} · Quỹ đầu ca ${money(current.opening_cash)}</p><p>Thu tiền mặt theo phiếu ${money(current.cash)} · Chuyển khoản ${money(current.transfer)} · ${current.receipts} phiếu · ${current.departures} lượt xe ra</p><p>${shiftAdjustments(current)}</p><p><strong>Quỹ dự kiến ${money(current.expected_cash)}</strong></p>`
        : `<p>${last ? 'Ca ' + last.id + ' của ' + esc(last.cashier) + ' bàn giao ' + money(last.counted_cash) + '. Số cần đối chiếu khi nhận: ' + money(agreed) + '.' : 'Demo dùng chung một quỹ tiền mặt. Sau khi mở ca đầu tiên, người giữ quỹ ghi thu và xác nhận xe qua bằng tài khoản của mình.'}</p>`
    }
    ${!current && last ? shiftDisputes(last) : ''}${form}<p id="shift-error" role="alert" hidden></p>
    <h3>Đã thu tiền · Chờ xe ra (${waiting.length})</h3>${shiftQueue(waiting, true)}
    ${shifts.some((s) => s.closed_at) ? '<h3>Biên bản gần đây</h3>' + shiftHistory(shifts) : ''}</section>`;
  const reload = () => showView('shifts');
  $('#shift-refresh').addEventListener('click', reload);
  const dialog = $('#ticket-dialog');
  dialog.addEventListener('close', reload);
  previewCleanups.push(() => dialog.removeEventListener('close', reload));
  const requestId = crypto.randomUUID();
  $('#drawer-form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    if (form.dataset.busy === '1') return;
    const action = event.submitter?.value;
    const cash = form.elements.cash.value;
    const note = form.elements.note?.value.trim() || '';
    const message = $('#shift-error');
    if ((action === 'approve' && !cash) || (action === 'dispute' && !note)) {
      message.textContent =
        action === 'approve' ? 'Nhập số tiền đã xác minh.' : 'Ghi lý do chênh lệch.';
      message.hidden = false;
      return;
    }
    form.dataset.busy = '1';
    const buttons = [...form.querySelectorAll('button')];
    buttons.forEach((b) => (b.disabled = true));
    let url = '/demo/shifts',
      body = { opening_cash: cash, previous_id: String(last?.id || 0) };
    if (pendingDispute) {
      url = '/demo/drawer-disputes/' + pendingDispute.id + '/resolve';
      body = { decision: action, note };
      if (action === 'approve') body.counted_cash = cash;
    } else if (action === 'dispute') {
      url += '/' + last.id + '/disputes';
      body = { counted_cash: cash, request_id: requestId, note };
    } else if (current) {
      url += '/' + current.id + '/close';
      body = { counted_cash: cash, note };
    }
    try {
      await api(url, { method: 'POST', body: new URLSearchParams(body) });
      if (version !== state.viewVersion) return;
      toast(
        action === 'dispute'
          ? 'Đã ghi nhận chênh lệch.'
          : pendingDispute
            ? 'Đã lưu kết quả kiểm quỹ.'
            : current
              ? 'Đã chốt ca và lưu biên bản.'
              : 'Đã nhận quỹ đầu ca.',
      );
      await reload();
    } catch (error) {
      if (version !== state.viewVersion) return;
      const message = $('#shift-error');
      message.textContent = error.message;
      message.hidden = false;
      if (error.uncertainWrite) {
        toast('Đang tra lại biên bản và người giữ quỹ.');
        await reload();
        return;
      }
      form.dataset.busy = '';
      buttons.forEach((b) => (b.disabled = false));
    }
  });
}
