import { useEffect, useState } from 'react'
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts'
import { api, useApi, sayi, para, yuzde, RISK_SINIF, Yukleniyor } from './ortak.jsx'

const SEGMENTLER = ['Şampiyonlar', 'Gelişen müşteriler', 'Risk altındaki müşteriler', 'Kaybedilmiş müşteriler']
const SAYFA = 25

export default function Liste() {
  const [f, setF] = useState({ segment: '', aksiyon: '', risk_duzeyi: '', ara: '' })
  const [sayfa, setSayfa] = useState(0)
  const [secili, setSecili] = useState(null)
  const [aks] = useApi('/aksiyonlar')
  const q = new URLSearchParams({ limit: SAYFA, offset: sayfa * SAYFA })
  Object.entries(f).forEach(([k, v]) => v && q.set(k, v))
  const [veri, hata] = useApi('/oncelik-listesi?' + q.toString())
  const degis = (k) => (e) => { setF({ ...f, [k]: e.target.value }); setSayfa(0) }

  return (
    <div className={'liste-duzen' + (secili ? ' detayli' : '')}>
      <section className="kutu">
        <div className="filtreler">
          <select value={f.segment} onChange={degis('segment')}>
            <option value="">Tüm segmentler</option>{SEGMENTLER.map(s => <option key={s}>{s}</option>)}
          </select>
          <select value={f.aksiyon} onChange={degis('aksiyon')}>
            <option value="">Tüm aksiyonlar</option>{(aks || []).map(a => <option key={a.aksiyon}>{a.aksiyon}</option>)}
          </select>
          <select value={f.risk_duzeyi} onChange={degis('risk_duzeyi')}>
            <option value="">Tüm risk düzeyleri</option>{['Yüksek', 'Orta', 'Düşük'].map(s => <option key={s}>{s}</option>)}
          </select>
          <input placeholder="Müşteri no" inputMode="numeric" value={f.ara} onChange={degis('ara')} />
        </div>
        {!veri ? <Yukleniyor hata={hata} /> : (
          <>
            <table className="tablo tiklanir">
              <thead><tr><th className="sag">Sıra</th><th>Müşteri</th><th>Segment</th><th className="sag">Son alışveriş</th>
                <th className="sag">Yıllık değer</th><th className="sag">Terk olasılığı</th><th className="sag">Beklenen kayıp</th><th>Önerilen aksiyon</th></tr></thead>
              <tbody>
                {veri.satirlar.map(m => (
                  <tr key={m.customer_id} className={secili === m.customer_id ? 'secili' : ''} onClick={() => setSecili(m.customer_id)}>
                    <td className="sag">{m.oncelik_sirasi}</td><td>{m.customer_id}</td><td>{m.segment.replace(' müşteriler', '')}</td>
                    <td className="sag">{m.yenilik} gün önce</td><td className="sag">{para(m.deger)}</td>
                    <td className="sag"><span className={RISK_SINIF[m.risk_duzeyi]}>{yuzde(m.risk * 100, 0)}</span></td>
                    <td className="sag">{para(m.beklenen_kayip)}</td><td>{m.aksiyon}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="sayfalama">
              <span>{sayi(veri.toplam)} müşteri · sayfa {sayfa + 1} / {Math.max(1, Math.ceil(veri.toplam / SAYFA))}</span>
              <button className="dugme" disabled={sayfa === 0} onClick={() => setSayfa(sayfa - 1)}>← Önceki</button>
              <button className="dugme" disabled={(sayfa + 1) * SAYFA >= veri.toplam} onClick={() => setSayfa(sayfa + 1)}>Sonraki →</button>
            </div>
          </>
        )}
      </section>
      {secili && <Detay id={secili} kapat={() => setSecili(null)} />}
    </div>
  )
}

function Detay({ id, kapat }) {
  const [d, hata] = useApi('/musteriler/' + id)
  const [gun, setGun] = useState(0)
  const [senaryo, setSenaryo] = useState(null)
  useEffect(() => { setGun(0); setSenaryo(null) }, [id])
  useEffect(() => {
    if (!d?.musteri) return
    const t = setTimeout(() => api('/tahmin', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ customer_id: id, ek_gun: gun }) }).then(setSenaryo).catch(() => setSenaryo(null)), 150)
    return () => clearTimeout(t)
  }, [gun, d, id])
  if (!d) return <aside className="kutu detay"><Yukleniyor hata={hata} /></aside>
  const m = d.musteri, r = d.rfm
  const harita = Object.fromEntries(d.aylik.map(a => [a.ay, a.harcama]))
  const aylik = []
  for (let t = new Date(2010, 0, 1); t <= new Date(2011, 11, 1); t.setMonth(t.getMonth() + 1)) {
    const k = t.getFullYear() + '-' + String(t.getMonth() + 1).padStart(2, '0')
    aylik.push({ ay: k.slice(2).replace('-', '/'), harcama: Math.round(harita[k] || 0) })
  }
  return (
    <aside className="kutu detay">
      <div className="kutu-baslik"><h2>Müşteri {id}</h2><button className="dugme" onClick={kapat}>Kapat ✕</button></div>
      {m ? (
        <>
          <div className="detay-izgara">
            <div><span>Segment</span><b>{m.segment}</b></div>
            <div><span>Öncelik sırası</span><b>{m.oncelik_sirasi}</b></div>
            <div><span>Son alışveriş</span><b>{m.yenilik} gün önce</b></div>
            <div><span>Fatura sayısı</span><b>{m.siklik}</b></div>
            <div><span>Yıllık değer</span><b>{para(m.deger)}</b></div>
            <div><span>Beklenen kayıp</span><b>{para(m.beklenen_kayip)}</b></div>
          </div>
          <div className="aksiyon-kutu"><span>Önerilen aksiyon</span><b>{m.aksiyon}</b></div>
        </>
      ) : <p className="not">{d.not}</p>}
      <h3>Aylık harcama (son 24 ay)</h3>
      <ResponsiveContainer width="100%" height={170}>
        <BarChart data={aylik} margin={{ top: 4, right: 4, left: -12, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke="#E6E2D6" />
          <XAxis dataKey="ay" tick={{ fontSize: 10 }} interval={2} />
          <YAxis tick={{ fontSize: 10 }} />
          <Tooltip formatter={(v) => para(v)} />
          <Bar dataKey="harcama" fill="#1F4E79" />
        </BarChart>
      </ResponsiveContainer>
      {m && (
        <>
          <h3>Senaryo: müşteri bir süre daha gelmezse</h3>
          <div className="kaydirici">
            <input type="range" min="0" max="180" step="10" value={gun} onChange={e => setGun(+e.target.value)} />
            <span>+{gun} gün</span>
          </div>
          {senaryo && (
            <div className="senaryo">
              <div><span>Bugünkü terk olasılığı</span><b>{yuzde(m.risk * 100, 0)}</b></div>
              <div><span>{gun} gün sonra</span><b><span className={RISK_SINIF[senaryo.risk_duzeyi]}>{yuzde(senaryo.terk_olasiligi * 100, 0)}</span></b></div>
            </div>
          )}
          <p className="not">Tahmin, kayıtlı terk modeline canlı olarak (POST /api/tahmin) sorulur.</p>
        </>
      )}
      {r && <p className="not">Tüm geçmiş RFM: son alışveriş {r.recency} gün, {r.frequency} fatura, {para(r.monetary)}.</p>}
    </aside>
  )
}
