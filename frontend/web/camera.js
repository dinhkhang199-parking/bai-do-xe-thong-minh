/* global esc */
/* exported bindCameraCapture, entryStationCamera */
'use strict';

const ENTRY_STATION_CAMERA = 'its_entry_station_camera';
function entryStationCamera() {
  return localStorage.getItem(ENTRY_STATION_CAMERA) || '';
}

// Camera frames enter the same validated image workflow as file uploads.
function bindCameraCapture(prefix, onCapture, onActive = () => {}, canResume = () => true) {
  const get = (suffix) => document.querySelector(`#${prefix}-camera-${suffix}`);
  const open = get('open'),
    panel = get('panel'),
    video = get('video');
  const shutter = get('shutter'),
    devices = get('devices'),
    message = get('message');
  const station = prefix === 'entry' ? get('station') : null;
  let preferred = station ? entryStationCamera() : '',
    paused = false,
    retry;
  if (station) station.checked = !!preferred;
  let stream = null,
    generation = 0,
    disposed = false,
    pending = false,
    capturing = false;
  function tell(text, error = false) {
    message.textContent = text;
    message.classList.toggle('camera-error', error);
  }
  function stopStream() {
    if (stream) stream.getTracks().forEach((track) => track.stop());
    stream = null;
    if (video.srcObject) video.pause();
    video.srcObject = null;
    shutter.disabled = true;
  }
  function suspend() {
    clearTimeout(retry);
    generation++;
    pending = false;
    capturing = false;
    stopStream();
    panel.hidden = true;
    open.disabled = false;
    devices.disabled = false;
    onActive(false);
  }
  function close() {
    paused = true;
    suspend();
  }
  function reconnect() {
    if (preferred && !paused && !disposed && !document.hidden && !stream && !pending && canResume())
      return start(preferred);
  }
  function retryLater() {
    clearTimeout(retry);
    if (preferred && !paused && !disposed) retry = setTimeout(reconnect, 4000);
  }
  function ready() {
    if (!hasFrame() || pending || capturing) return;
    shutter.disabled = false;
    if (
      prefix === 'entry' &&
      canResume() &&
      ([open, devices, station, document.body].includes(document.activeElement) ||
        (preferred &&
          ['entry-submit', 'entry-drop', 'entry-reset'].includes(document.activeElement?.id)) ||
        document.activeElement?.dataset?.view === 'entry')
    )
      get('reader')?.focus({ preventScroll: true });
    if (prefix === 'exit' && [open, devices].includes(document.activeElement))
      document.querySelector('#exit-rfid')?.focus({ preventScroll: true });
    const label = stream.getVideoTracks()[0]?.label;
    const size = `${video.videoWidth} × ${video.videoHeight}`;
    tell(
      /camo/i.test(label || '')
        ? `Đã mở ${label} · ${size}. Kiểm tra biển số trong khung. Nếu hình xám, mở Camo trên iPhone.`
        : `Camera sẵn sàng · ${label ? label + ' · ' : ''}${size}`,
    );
  }
  function hasFrame() {
    const track = stream?.getVideoTracks()[0];
    return (
      track &&
      track.readyState !== 'ended' &&
      !track.muted &&
      video.readyState >= 2 &&
      video.videoWidth &&
      video.videoHeight
    );
  }
  async function start(deviceId = '') {
    if (disposed || pending) return;
    clearTimeout(retry);
    const request = ++generation;
    stopStream();
    capturing = false;
    pending = true;
    panel.hidden = false;
    onActive(true);
    open.disabled = true;
    devices.disabled = true;
    tell('Đang mở camera…');
    let acquired = null;
    try {
      const media = globalThis.navigator?.mediaDevices;
      if (globalThis.isSecureContext === false)
        throw new Error(
          'Mở trang bằng HTTPS hoặc localhost để dùng camera. Trên điện thoại, bạn có thể chọn Camera điện thoại bên dưới.',
        );
      if (!media?.getUserMedia)
        throw new Error(
          'Trình duyệt này chưa hỗ trợ camera trực tiếp. Hãy mở bằng Chrome/Edge, hoặc dùng Camera điện thoại.',
        );
      acquired = await media.getUserMedia({
        audio: false,
        video: {
          width: { ideal: 1920 },
          height: { ideal: 1080 },
          ...(deviceId
            ? { deviceId: { exact: deviceId } }
            : { facingMode: { ideal: 'environment' } }),
        },
      });
      if (disposed || request !== generation) {
        acquired.getTracks().forEach((track) => track.stop());
        return;
      }
      stream = acquired;
      video.srcObject = stream;
      stream.getVideoTracks().forEach((track) => {
        track.addEventListener('ended', () => {
          if (stream !== acquired) return;
          suspend();
          panel.hidden = false;
          onActive(true);
          tell(
            preferred
              ? 'Đã mất camera của trạm. Đang chờ kết nối lại…'
              : 'Camera đã ngắt kết nối. Kiểm tra thiết bị rồi mở lại.',
            true,
          );
          retryLater();
        });
        track.addEventListener('mute', () => {
          if (stream !== acquired) return;
          shutter.disabled = true;
          tell('Camera tạm ngừng gửi hình. Kiểm tra lại hình trực tiếp.', true);
        });
        track.addEventListener('unmute', () => {
          if (stream === acquired) ready();
        });
      });
      await video.play();
      if (disposed || request !== generation) {
        acquired.getTracks().forEach((track) => track.stop());
        return;
      }
      pending = false;
      open.disabled = false;
      devices.disabled = false;
      tell('Đang chờ hình từ camera…');
      ready();
      // Device labels become available after camera permission is granted.
      try {
        const list = (await media.enumerateDevices()).filter(
          (device) => device.kind === 'videoinput',
        );
        if (disposed || request !== generation) return;
        const active = acquired.getVideoTracks()[0]?.getSettings().deviceId;
        devices.innerHTML =
          '<option value="">Camera mặc định</option>' +
          list
            .map(
              (device, index) =>
                `<option value="${esc(device.deviceId)}">${esc(device.label || `Camera ${index + 1}`)}</option>`,
            )
            .join('');
        devices.value = list.some((device) => device.deviceId === active) ? active : '';
      } catch (_) {
        /* Preview remains usable when device listing is restricted. */
      }
    } catch (error) {
      if (disposed || request !== generation) {
        acquired?.getTracks().forEach((track) => track.stop());
        return;
      }
      stopStream();
      pending = false;
      open.disabled = false;
      devices.disabled = false;
      const explanations = {
        NotAllowedError:
          'Chưa được cấp quyền camera. Cho phép camera trong trình duyệt rồi thử lại.',
        SecurityError: 'Trình duyệt đang chặn camera. Hãy mở trang bằng HTTPS hoặc localhost.',
        NotFoundError: 'Không tìm thấy camera. Kết nối webcam/USB, hoặc dùng camera điện thoại.',
        NotReadableError: 'Camera đang được ứng dụng khác sử dụng. Đóng ứng dụng đó rồi thử lại.',
        OverconstrainedError: 'Camera đã chọn không còn khả dụng. Chọn camera khác rồi thử lại.',
      };
      if (
        preferred &&
        ['NotFoundError', 'NotReadableError', 'OverconstrainedError'].includes(error.name)
      ) {
        tell(
          'Đang chờ camera đã lưu. Kiểm tra dây và mở Camo nếu dùng iPhone. Bỏ chọn chế độ trạm để đổi camera.',
          true,
        );
        retryLater();
        return;
      }
      // Only an explicit action should retry a denied permission.
      if (error.name === 'NotAllowedError' || error.name === 'SecurityError') paused = true;
      tell(
        explanations[error.name] ||
          (error.name === 'Error'
            ? error.message
            : 'Không mở được camera. Kiểm tra thiết bị và quyền truy cập rồi thử lại.'),
        true,
      );
    }
  }
  async function frame(fresh = false) {
    if (disposed || capturing || pending || !stream) return;
    if (!hasFrame()) {
      tell('Chờ camera hiện hình rồi chụp lại.', true);
      return;
    }
    const request = generation;
    capturing = true;
    shutter.disabled = true;
    try {
      if (fresh) {
        if (!video.requestVideoFrameCallback)
          throw new Error('Trình duyệt chưa hỗ trợ chờ khung hình mới. Hãy dùng Edge hoặc Chrome.');
        await new Promise((resolve, reject) => {
          const callback = video.requestVideoFrameCallback(() => {
            clearTimeout(timer);
            resolve();
          });
          const timer = setTimeout(() => {
            video.cancelVideoFrameCallback(callback);
            reject(
              new Error('Camera chưa gửi khung hình mới. Kiểm tra hình trực tiếp rồi quẹt lại.'),
            );
          }, 1500);
        });
        if (disposed || generation !== request || !hasFrame()) return;
      }
      const canvas = document.createElement('canvas');
      const scale = Math.min(1, 2560 / Math.max(video.videoWidth, video.videoHeight));
      canvas.width = Math.round(video.videoWidth * scale);
      canvas.height = Math.round(video.videoHeight * scale);
      const context = canvas.getContext('2d');
      if (!context) throw new Error('Không tạo được ảnh từ camera. Hãy thử chụp lại.');
      context.drawImage(video, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.92));
      if (disposed || request !== generation || (fresh && !hasFrame())) return;
      if (!blob) throw new Error('Camera chưa tạo được ảnh. Hãy thử chụp lại.');
      return new File([blob], `camera-${prefix}-${Date.now()}.jpg`, { type: 'image/jpeg' });
    } catch (error) {
      if (!disposed && request === generation) tell(error.message, true);
    } finally {
      if (!disposed && request === generation) {
        capturing = false;
        shutter.disabled = !hasFrame();
      }
    }
  }
  open.addEventListener('click', () => {
    paused = false;
    return start(preferred);
  });
  station?.addEventListener('change', () => {
    if (!station.checked) {
      localStorage.removeItem(ENTRY_STATION_CAMERA);
      preferred = '';
      clearTimeout(retry);
      if (!stream) close();
      return;
    }
    const id = stream?.getVideoTracks()[0]?.getSettings().deviceId;
    if (!id || !hasFrame() || pending) {
      station.checked = false;
      tell('Mở camera, chọn đúng nguồn và kiểm tra hình trước khi ghi nhớ trạm.', true);
      return;
    }
    preferred = id;
    localStorage.setItem(ENTRY_STATION_CAMERA, id);
    paused = false;
    ready();
  });
  get('close').addEventListener('click', close);
  shutter.addEventListener('click', async () => {
    const file = await frame();
    if (file && onCapture(file) !== false) suspend();
  });
  devices.addEventListener('change', () => {
    if (preferred && devices.value !== preferred) {
      devices.value = preferred;
      tell('Bỏ chọn chế độ trạm trước khi đổi camera.', true);
      return;
    }
    return start(devices.value);
  });
  video.addEventListener('loadeddata', ready);
  const native = get('native');
  get('phone').addEventListener('click', () => {
    close();
    native.click();
  });
  native.addEventListener('change', () => {
    if (native.files[0]) onCapture(native.files[0]);
    native.value = '';
  });
  const visibility = () => {
    if (document.hidden) suspend();
    else reconnect();
  };
  const leave = () => suspend();
  const escape = (event) => {
    if (event.key === 'Escape' && !panel.hidden) close();
  };
  document.addEventListener('visibilitychange', visibility);
  document.addEventListener('keydown', escape);
  globalThis.addEventListener?.('pagehide', leave);
  globalThis.addEventListener?.('pageshow', reconnect);
  if (station) globalThis.navigator?.mediaDevices?.addEventListener?.('devicechange', reconnect);
  return {
    close,
    suspend,
    frame,
    async frameForExit() {
      const saved = entryStationCamera();
      if (!stream && saved) await start(saved);
      return frame(true);
    },
    reconnect,
    dispose() {
      disposed = true;
      close();
      document.removeEventListener('visibilitychange', visibility);
      document.removeEventListener('keydown', escape);
      globalThis.removeEventListener?.('pagehide', leave);
      globalThis.removeEventListener?.('pageshow', reconnect);
      if (station)
        globalThis.navigator?.mediaDevices?.removeEventListener?.('devicechange', reconnect);
    },
  };
}
