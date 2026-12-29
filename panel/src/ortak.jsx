import { useEffect, useState } from 'react'

export async function api(yol, secenek) {
  const r = await fetch('/api' + yol, secenek)
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText)
  return r.json()
}

export function useApi(yol, bagimlilik = []) {
  const [veri, setVeri] = useState(null)
  const [hata, setHata] = useState(null)
  useEffect(() => {
    let iptal = false
    setHata(null)
    api(yol).then(v => !iptal && setVeri(v)).catch(e => !iptal && setHata(e.message))
    return () => { iptal = true }
  }, [yol, ...bagimlilik])
  return [veri, hata]
}

const nf = (d) => new Intl.NumberFormat('tr-TR', { minimumFractionDigits: d, maximumFractionDigits: d })
export const sayi = (x, d = 0) => (x == null || isNaN(x) ? '–' : nf(d).format(x))
export const para = (x, d = 0) => (x == null ? '–' : '£' + sayi(x, d))
export const yuzde = (x, d = 1) => (x == null ? '–' : '%' + sayi(x, d))
export const kisaPara = (x) => x == null ? '–' : Math.abs(x) >= 1e6 ? '£' + sayi(x / 1e6, 2) + ' milyon' : Math.abs(x) >= 1e3 ? '£' + sayi(x / 1e3, 0) + ' bin' : para(x)

export const SEG_RENK = {
  'Şampiyonlar': '#1F4E79', 'Gelişen müşteriler': '#3B7A57',
  'Risk altındaki müşteriler': '#C0722B', 'Kaybedilmiş müşteriler': '#8A8F98',
}
export const RISK_SINIF = { 'Yüksek': 'rozet yuksek', 'Orta': 'rozet orta', 'Düşük': 'rozet dusuk' }

export function Kart({ etiket, deger, alt, vurgu }) {
  return (
    <div className="kart">
      <div className="kart-etiket">{etiket}</div>
      <div className={'kart-deger' + (vurgu ? ' ' + vurgu : '')}>{deger}</div>
      {alt && <div className="kart-alt">{alt}</div>}
    </div>
  )
}

export function Yukleniyor({ hata }) {
  return <div className="bilgi">{hata ? 'Veri alınamadı: ' + hata : 'Yükleniyor…'}</div>
}
