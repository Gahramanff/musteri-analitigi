import { BarChart, Bar, XAxis, YAxis, Tooltip, Legend, ResponsiveContainer, CartesianGrid } from 'recharts'
import { useApi, Kart, Yukleniyor, sayi, para, yuzde, kisaPara } from './ortak.jsx'

export default function Genel({ ozet, git }) {
  const [seg, h1] = useApi('/segmentler')
  const [aks, h2] = useApi('/aksiyonlar')
  if (!ozet || !seg || !aks) return <Yukleniyor hata={h1 || h2} />
  const grafik = seg.map(s => ({ ad: s.segment.replace(' müşteriler', ''), 'Müşteri payı': +s.musteri_payi.toFixed(1), 'Ciro payı': +s.ciro_payi.toFixed(1) }))
  return (
    <>
      <div className="kartlar">
        <Kart etiket="Aktif müşteri (son 12 ay)" deger={sayi(ozet.aktif_musteri)} alt={`Tüm geçmişte ${sayi(ozet.rfm_musteri)} müşteri`} />
        <Kart etiket="Yüksek riskli müşteri" deger={sayi(ozet.yuksek_riskli)} alt="Terk olasılığı %70 ve üstü" vurgu="kirmizi" />
        <Kart etiket="Beklenen kayıp (12 ay)" deger={kisaPara(ozet.toplam_beklenen_kayip)} alt="Σ terk olasılığı × yıllık değer" vurgu="turuncu" />
        <Kart etiket="Aktif müşterilerin yıllık cirosu" deger={kisaPara(ozet.toplam_yillik_deger)} alt={`Ortalama terk olasılığı ${yuzde(ozet.ortalama_risk * 100, 0)}`} />
      </div>

      <div className="iki-sutun">
        <section className="kutu">
          <h2>Segmentler: müşteri ve ciro payı</h2>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={grafik} margin={{ top: 8, right: 8, left: -8, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke="#E6E2D6" />
              <XAxis dataKey="ad" tick={{ fontSize: 12 }} />
              <YAxis unit="%" tick={{ fontSize: 12 }} />
              <Tooltip formatter={(v) => '%' + sayi(v, 1)} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar dataKey="Müşteri payı" fill="#8A8F98" radius={[3, 3, 0, 0]} />
              <Bar dataKey="Ciro payı" fill="#1F4E79" radius={[3, 3, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </section>
        <section className="kutu">
          <h2>Segmentlere göre terk riski</h2>
          <table className="tablo">
            <thead><tr><th>Segment</th><th className="sag">Aktif müşteri</th><th className="sag">Ort. risk</th><th className="sag">Beklenen kayıp</th></tr></thead>
            <tbody>
              {seg.map(s => (
                <tr key={s.segment}>
                  <td>{s.segment}</td><td className="sag">{sayi(s.aktif_musteri)}</td>
                  <td className="sag">{yuzde((s.ort_risk || 0) * 100, 0)}</td><td className="sag">{para(s.beklenen_kayip)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="not">Değerli müşterilerin terk riski düşük ama yıllık değerleri yüksek; bu yüzden beklenen kaybın önemli kısmını taşırlar.</p>
        </section>
      </div>

      <section className="kutu">
        <div className="kutu-baslik">
          <h2>Önerilen aksiyonlar</h2>
          <button className="dugme" onClick={() => git('liste')}>Öncelik listesine git →</button>
        </div>
        <table className="tablo">
          <thead><tr><th>Aksiyon</th><th className="sag">Müşteri</th><th className="sag">Ort. risk</th><th className="sag">Yıllık değer</th><th className="sag">Beklenen kayıp</th></tr></thead>
          <tbody>
            {aks.map(a => (
              <tr key={a.aksiyon}>
                <td>{a.aksiyon}</td><td className="sag">{sayi(a.musteri)}</td><td className="sag">{yuzde(a.ort_risk * 100, 0)}</td>
                <td className="sag">{para(a.yillik_deger)}</td><td className="sag">{para(a.beklenen_kayip)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  )
}
