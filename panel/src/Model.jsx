import { LineChart, Line, XAxis, YAxis, Tooltip, Legend, ResponsiveContainer, CartesianGrid, BarChart, Bar } from 'recharts'
import { useApi, Yukleniyor, sayi } from './ortak.jsx'

const ADLAR = { yenilik: 'Yenilik', siklik: 'Sıklık', parasal: 'Parasal değer', ort_siparis: 'Ort. sipariş tutarı', musteri_yasi: 'Müşteri yaşı',
  ort_aralik: 'Alışverişler arası süre', tek_alisveris: 'Tek alışveriş', urun_cesidi: 'Ürün çeşitliliği', iade_orani: 'İade oranı',
  siklik_son90: 'Son 90 gün sıklık', siklik_onceki90: 'Önceki 90 gün sıklık', parasal_son90: 'Son 90 gün harcama', trend_siklik: 'Sıklık eğilimi' }

export default function Model() {
  const [m, hata] = useApi('/model')
  if (!m) return <Yukleniyor hata={hata} />
  const kayan = (m.kayan || []).map(r => ({ kesit: new Date(r['Test kesiti']).toLocaleDateString('tr-TR', { month: 'short', year: 'numeric' }),
    'Lojistik regresyon': r['ROC-AUC Lojistik Regresyon'], 'Gradyan artırma': r['ROC-AUC Gradyan Artırma'], 'Yenilik kuralı': r['ROC-AUC Yenilik kuralı'] }))
  const segAd = (k) => 'Segment: ' + ((m.segment_adlari || {})[k.slice(4)] || k.slice(4)).replace(' müşteriler', '')
  const onem = (m.onem || []).map(r => ({ ad: ADLAR[r.ad] || (r.ad.startsWith('seg_') ? segAd(r.ad) : r.ad), deger: r['Önem (PR-AUC düşüşü)'] })).reverse()
  return (
    <>
      <section className="kutu">
        <h2>Test döneminde model karşılaştırması ({m.test_kesiti})</h2>
        <table className="tablo">
          <thead><tr><th>Model</th>{['Doğruluk', 'Kesinlik', 'Duyarlılık', 'F1', 'ROC-AUC', 'PR-AUC', 'Lift@%10'].map(k => <th key={k} className="sag">{k}</th>)}</tr></thead>
          <tbody>{(m.karsilastirma || []).map(r => (
            <tr key={r.ad}><td>{r.ad}</td>{['Doğruluk', 'Kesinlik', 'Duyarlılık', 'F1', 'ROC-AUC', 'PR-AUC', 'Lift@%10'].map(k => <td key={k} className="sag">{sayi(r[k], 3)}</td>)}</tr>
          ))}</tbody>
        </table>
        <p className="not">Kullanılan model: {m.model}. Lojistik regresyon ve gradyan artırma başa baştır; daha sade ve yorumlanabilir olduğu için lojistik regresyon seçilmiştir.</p>
      </section>
      <div className="iki-sutun">
        <section className="kutu">
          <h2>Farklı test dönemlerinde ROC-AUC</h2>
          <ResponsiveContainer width="100%" height={250}>
            <LineChart data={kayan} margin={{ top: 8, right: 12, left: -8, bottom: 0 }}>
              <CartesianGrid stroke="#E6E2D6" />
              <XAxis dataKey="kesit" tick={{ fontSize: 12 }} />
              <YAxis domain={[0.6, 0.85]} tick={{ fontSize: 12 }} tickFormatter={(v) => sayi(v, 2)} />
              <Tooltip formatter={(v) => sayi(v, 3)} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line dataKey="Lojistik regresyon" stroke="#1F4E79" strokeWidth={2} />
              <Line dataKey="Gradyan artırma" stroke="#3B7A57" strokeWidth={2} />
              <Line dataKey="Yenilik kuralı" stroke="#C0722B" strokeWidth={2} strokeDasharray="4 3" />
            </LineChart>
          </ResponsiveContainer>
        </section>
        <section className="kutu">
          <h2>En belirleyici öznitelikler</h2>
          <ResponsiveContainer width="100%" height={250}>
            <BarChart data={onem} layout="vertical" margin={{ top: 4, right: 12, left: 60, bottom: 0 }}>
              <CartesianGrid horizontal={false} stroke="#E6E2D6" />
              <XAxis type="number" tick={{ fontSize: 11 }} tickFormatter={(v) => sayi(v, 3)} />
              <YAxis type="category" dataKey="ad" tick={{ fontSize: 11 }} width={110} />
              <Tooltip formatter={(v) => sayi(v, 4)} />
              <Bar dataKey="deger" fill="#1F4E79" name="PR-AUC düşüşü" />
            </BarChart>
          </ResponsiveContainer>
        </section>
      </div>
      <section className="kutu">
        <h2>Olasılık kalibrasyonu</h2>
        <table className="tablo">
          <thead><tr><th>Model</th><th className="sag">Brier skoru</th><th className="sag">Kalibrasyon hatası</th><th className="sag">Ortalama tahmin</th><th className="sag">Gerçek terk oranı</th></tr></thead>
          <tbody>{(m.kalibrasyon || []).map(r => (
            <tr key={r.ad}><td>{r.ad}</td><td className="sag">{sayi(r['Brier skoru'], 3)}</td><td className="sag">{sayi(r['Beklenen kalibrasyon hatası'], 3)}</td>
              <td className="sag">{sayi(r['Ortalama tahmin'], 3)}</td><td className="sag">{sayi(r['Gerçek terk oranı'], 3)}</td></tr>
          ))}</tbody>
        </table>
        <p className="not">Kalibrasyon hatası, tahmin edilen olasılık ile gerçekleşen terk oranı arasındaki ortalama farktır. Eğitim dönemindeki terk oranı test dönemindekinden yüksek olduğu için izotonik kalibrasyon olasılıkları yukarı kaydırmış ve hatayı artırmıştır; bu nedenle sistem hatası daha düşük olan modeli kullanır.</p>
      </section>
    </>
  )
}
