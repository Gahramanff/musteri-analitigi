import { useEffect, useState } from 'react'
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, ReferenceLine } from 'recharts'
import { api, Kart, Yukleniyor, sayi, para, yuzde, kisaPara } from './ortak.jsx'

export default function Simulasyon({ ozet }) {
  const [butce, setButce] = useState(10000)
  const [maliyet, setMaliyet] = useState(20)
  const [basari, setBasari] = useState(20)
  const [s, setS] = useState(null)
  const [hata, setHata] = useState(null)
  useEffect(() => {
    const t = setTimeout(() => api(`/simulasyon?butce=${butce}&maliyet=${maliyet}&basari=${basari / 100}`).then(setS).catch(e => setHata(e.message)), 120)
    return () => clearTimeout(t)
  }, [butce, maliyet, basari])

  return (
    <>
      <section className="kutu">
        <h2>Kampanya varsayımları</h2>
        <div className="girdiler">
          <Girdi etiket="Kampanya bütçesi" deger={para(butce)} min={0} max={100000} step={1000} v={butce} set={setButce} />
          <Girdi etiket="Müşteri başına temas maliyeti" deger={para(maliyet)} min={1} max={100} step={1} v={maliyet} set={setMaliyet} />
          <Girdi etiket="Kampanya başarı oranı" deger={yuzde(basari, 0)} min={5} max={50} step={1} v={basari} set={setBasari} />
        </div>
        <p className="not">Müşteriler öncelik sırasına (terk olasılığı × yıllık değer) göre seçilir. Maliyet ve başarı oranı veride yoktur; varsayımdır ve gerçek kampanyada A/B testiyle ölçülmelidir.</p>
      </section>
      {!s ? <Yukleniyor hata={hata} /> : (
        <>
          <div className="kartlar">
            <Kart etiket="Ulaşılan müşteri" deger={sayi(s.ulasilan_musteri)} alt={`Harcanan ${para(s.harcanan)}`} />
            <Kart etiket="Yakalanan beklenen kayıp" deger={kisaPara(s.yakalanan_beklenen_kayip)} alt={`Toplam beklenen kaybın ${yuzde(s.kayip_payi)}'i`} />
            <Kart etiket="Kurtarılan ciro (beklenen)" deger={kisaPara(s.kurtarilan_ciro)} vurgu="yesil" alt={`Net kazanç ${kisaPara(s.net_kazanc)}`} />
            <Kart etiket="Getiri / maliyet" deger={s.getiri_maliyet ? sayi(s.getiri_maliyet, 1) + '×' : '–'} alt={`Kâr en yüksek: ${sayi(s.en_iyi_musteri_sayisi)} müşteri`} />
          </div>
          <div className="iki-sutun">
            <section className="kutu">
              <h2>Ulaşılan müşteri sayısına göre net kazanç</h2>
              <ResponsiveContainer width="100%" height={260}>
                <LineChart data={s.egri} margin={{ top: 8, right: 12, left: 20, bottom: 0 }}>
                  <CartesianGrid stroke="#E6E2D6" />
                  <XAxis dataKey="musteri" type="number" domain={[0, 'dataMax']} tick={{ fontSize: 12 }} />
                  <YAxis tickFormatter={(v) => '£' + sayi(v / 1000) + ' bin'} tick={{ fontSize: 12 }} />
                  <Tooltip formatter={(v) => para(v)} labelFormatter={(l) => sayi(l) + ' müşteri'} />
                  <ReferenceLine x={s.ulasilan_musteri} stroke="#C0722B" strokeDasharray="4 3" label={{ value: 'Bütçe', fontSize: 11, fill: '#C0722B' }} />
                  <ReferenceLine y={0} stroke="#555" />
                  <Line dataKey="net" stroke="#1F4E79" strokeWidth={2} dot={false} name="Net kazanç" />
                </LineChart>
              </ResponsiveContainer>
            </section>
            <section className="kutu">
              <h2>Ulaşılan müşterilere önerilen aksiyonlar</h2>
              <table className="tablo">
                <tbody>
                  {Object.entries(s.aksiyon_dagilimi).map(([a, n]) => <tr key={a}><td>{a}</td><td className="sag">{sayi(n)}</td></tr>)}
                </tbody>
              </table>
              <p className="not">Beklenen terk eden müşteri (ulaşılanlar içinde): {sayi(s.beklenen_terk_eden)}</p>
            </section>
          </div>
        </>
      )}
    </>
  )
}

function Girdi({ etiket, deger, min, max, step, v, set }) {
  return (
    <label className="girdi">
      <span>{etiket}</span><b>{deger}</b>
      <input type="range" min={min} max={max} step={step} value={v} onChange={e => set(+e.target.value)} />
    </label>
  )
}
