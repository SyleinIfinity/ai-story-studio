import { useState } from 'react'
import { Cable, RefreshCw, Check, LogIn, LogOut, HardDrive } from 'lucide-react'
import { api, providers, stamp, type Agent, type Home } from './types'
import { Field } from './ui'
export function SettingsPanel({
  home,
  agents,
  refresh,
  run,
  notice,
}: {
  home: Home
  agents: boolean
  refresh: () => Promise<void>
  run: (fn: () => Promise<unknown>) => void
  notice: (v: string) => void
}) {
  const [settings, S] = useState({ ...home.settings }),
    [provider, P] = useState<Agent>(home.settings.provider),
    [models, M] = useState<string[]>([])
  const con = home.agents[provider]
  const action = (a: string) =>
    run(async () => {
      if (
        a === 'logout' &&
        !confirm(
          'Đăng xuất khỏi CLI dùng chung cũng ảnh hưởng các ứng dụng khác. Tiếp tục?',
        )
      )
        return
      const r = await api('agent/' + provider + '/' + a, {
        confirmed: a === 'logout',
      })
      await refresh()
      notice(r.message)
    })
  const save = () =>
    run(async () => {
      await api('settings', {
        ...settings,
        provider: agents ? provider : settings.provider,
      })
      await refresh()
      notice('Đã lưu cài đặt.')
    })
  return (
    <>
      {agents ? (
        <>
          <Field label="Chọn Agent">
            <select
              value={provider}
              onChange={(e) => {
                P(e.target.value as Agent)
                M([])
              }}
            >
              {Object.entries(providers).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </Field>
          <div className="connection-box">
            <div>
              <Cable />
              <strong>{providers[provider]}</strong>
            </div>
            <dl>
              <dt>Cài đặt</dt>
              <dd>{con.installed ? 'Có sẵn' : 'Chưa cài'}</dd>
              <dt>Kết nối</dt>
              <dd>{con.message}</dd>
              {con.account && (
                <>
                  <dt>Tài khoản</dt>
                  <dd>{con.account}</dd>
                </>
              )}
              {con.quota?.map((q) => (
                <div key={q.group + q.window}>
                  {q.group} · {q.window === 'weekly' ? 'tuần' : '5 giờ'} · còn{' '}
                  {Math.round(q.remaining * 100)}%
                </div>
              ))}
              <dt>Kiểm tra gần nhất</dt>
              <dd>{stamp(con.checked)}</dd>
            </dl>
          </div>
          <div className="controls">
            <button disabled={!con.installed} onClick={() => action('check')}>
              <RefreshCw />
              {con.ready ? 'Kết nối lại' : 'Kiểm tra kết nối'}
            </button>
            {provider !== 'mock' && (
              <>
                <button
                  disabled={!con.installed}
                  onClick={() => action('login')}
                >
                  <LogIn />
                  Đăng nhập
                </button>
                <button
                  disabled={!con.ready}
                  onClick={() => action('disconnect')}
                >
                  Ngắt kết nối
                </button>
                <button disabled={!con.ready} onClick={() => action('logout')}>
                  <LogOut />
                  Đăng xuất
                </button>
              </>
            )}
          </div>
          <Field label="Chọn mô hình">
            <input
              list="agent-models"
              value={settings.model}
              disabled={provider === 'mock'}
              onChange={(e) => S({ ...settings, model: e.target.value })}
              placeholder="Mặc định của CLI"
            />
            <datalist id="agent-models">
              {models.map((m) => (
                <option key={m}>{m}</option>
              ))}
            </datalist>
          </Field>
          {provider !== 'mock' && (
            <button
              disabled={!con.installed}
              onClick={() =>
                run(async () => {
                  const m = await api<string[]>('models/' + provider)
                  M(m)
                  notice(
                    m.length
                      ? 'Đã tải danh sách. Chọn mô hình trong ô phía trên.'
                      : 'CLI chưa cung cấp danh sách. Có thể nhập mã mô hình.',
                  )
                })
              }
            >
              Tải danh sách mô hình
            </button>
          )}
          {home.open &&
            Object.entries(home.open.sessions).map(([key, s]) => (
              <p key={key} className="session-info">
                <strong>
                  {
                    {
                      story: 'Truyện',
                      audio: 'Âm thanh',
                      visual: 'Hình ảnh',
                      quality: 'Đánh giá',
                    }[key]
                  }
                </strong>{' '}
                · {providers[s.provider] || 'Gemini CLI (phiên cũ)'}
                <small>
                  {s.thread_id || 'Phiên mới'} · {stamp(s.last_activity)}
                </small>
                {Object.keys(s.usage).length > 0 && (
                  <small>{JSON.stringify(s.usage)}</small>
                )}
              </p>
            ))}
        </>
      ) : (
        <>
          <label className="check">
            <input
              type="checkbox"
              checked={settings.autosave}
              onChange={(e) => S({ ...settings, autosave: e.target.checked })}
            />
            Tự động lưu khi chỉnh sửa
          </label>
          <p className="muted">
            Giọng đọc tiếng Việt, phụ đề và dựng phim đều chạy trực tiếp trên máy tính của bạn, không phát sinh chi phí.
          </p>
          <details className="advanced-disclosure">
            <summary>Cài đặt kỹ thuật (Nâng cao)</summary>
            <div className="advanced-disclosure-body">
              <h3>Công cụ cục bộ</h3>
              <div className="tool-list">
                {['ffmpeg', 'ffprobe'].map((k) => (
                  <span key={k}>
                    <HardDrive />
                    {k === 'ffmpeg' ? 'FFmpeg' : 'FFprobe'} ·{' '}
                    {home[k as 'ffmpeg'] ? 'Sẵn sàng' : 'Chưa cài'}
                  </span>
                ))}
              </div>
              <p>
                VieNeu v3 Turbo ·{' '}
                {home.media_policy.vieneu
                  ? home.media_policy.vieneu_version +
                    ' · ' +
                    Object.keys(home.media_policy.vieneu_voices).length +
                    ' giọng ngoại tuyến'
                  : 'Chưa cài mô hình'}
              </p>
              {(['vieneu', 'whisper'] as const).map((engine) => {
                const verified = home.media_policy[`${engine}_compute`]
                const key = `${engine}_device` as const
                return (
                  <Field
                    key={engine}
                    label={
                      engine === 'vieneu'
                        ? 'Thiết bị đọc VieNeu'
                        : 'Thiết bị căn phụ đề'
                    }
                  >
                    <select
                      value={settings[key]}
                      onChange={(e) => S({ ...settings, [key]: e.target.value })}
                    >
                      <option value="auto">
                        Tự chọn · {verified?.automatic ? 'CUDA ' + verified.precision : 'CPU'}
                      </option>
                      <option value="cpu">
                        CPU · {engine === 'vieneu' ? 'FP32' : 'INT8'}
                      </option>
                      <option value="cuda" disabled={!verified}>
                        NVIDIA CUDA{verified ? '' : ' · chưa đạt kiểm định'}
                      </option>
                    </select>
                  </Field>
                )
              })}
              {home.media_policy.whisper_compute &&
                (settings.whisper_device === 'cuda' ||
                  (settings.whisper_device === 'auto' && home.media_policy.whisper_compute.automatic)) && (
                  <Field label="Độ chính xác CUDA cho phụ đề">
                    <select
                      value={settings.whisper_precision}
                      onChange={(e) =>
                        S({ ...settings, whisper_precision: e.target.value })
                      }
                    >
                  <option value="auto">Tự chọn</option>
                  {home.media_policy.whisper_compute.precisions.map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
              </Field>
            )}
          <label className="check">
            <input
              type="checkbox"
              checked={settings.gpu_fallback}
              onChange={(e) =>
                S({ ...settings, gpu_fallback: e.target.checked })
              }
            />
            Cho phép thử lại trên CPU khi CUDA gặp lỗi
          </label>
          <h3>Chỉ sử dụng miễn phí và quyền lợi thuê bao hiện có</h3>
          <p>Giọng đọc eSpeak NG và phụ đề theo lời đọc xử lý trên máy.</p>
          <p>
            Faster-Whisper ·{' '}
            {home.media_policy.whisper
              ? 'Sẵn sàng'
              : home.media_policy.whisper_error ||
                'Chưa cấu hình mô hình ngoại tuyến'}
          </p>
          <p>
            Piper ·{' '}
            {home.media_policy.piper
              ? 'Sẵn sàng'
              : 'Chưa cấu hình giọng ngoại tuyến'}
          </p>
          <p>
            Google Flow dùng trình duyệt và nhập tệp thủ công. Duyệt hạn mức
            trong xưởng video.
          </p>
          <p>Gemini TTS · {home.media_policy.google}</p>
          <p>
            Ảnh Codex và Antigravity dùng hạn mức thuê bao. Ứng dụng kiểm tra
            hạn mức trước mỗi lần tạo. Video AI dùng Google Flow.
          </p>
          <p>Mô phỏng chỉ hoạt động khi chọn Agent mô phỏng kiểm thử.</p>
            </div>
          </details>
        </>
      )}
      <footer>
        <button className="primary" onClick={save}>
          <Check />
          Lưu cài đặt
        </button>
      </footer>
    </>
  )
}
