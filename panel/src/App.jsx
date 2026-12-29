import { useState } from 'react'
import { useApi, sayi } from './ortak.jsx'
import Genel from './Genel.jsx'
import Liste from './Liste.jsx'
import Simulasyon from './Simulasyon.jsx'
import Model from './Model.jsx'

const SEKMELER = [
  ['genel', 'Genel bakış'], ['liste', 'Öncelik listesi'], ['simulasyon', 'Bütçe simülasyonu'], ['model', 'Model başarımı'],
]

export default function App() {
  const [sekme, setSekme] = useState('genel')
  const [ozet] = useApi('/ozet')
  return (
    <div className="sayfa">
      <header className="ust">
        <div>
          <h1>Müşteri elde tutma paneli</h1>
          <p className="ust-alt">
            RFM segmentasyonu · terk tahmini · karar desteği
            {ozet && <> · Puanlama tarihi {new Date(ozet.puanlama_tarihi).toLocaleDateString('tr-TR')} · {sayi(ozet.aktif_musteri)} aktif müşteri</>}
          </p>
        </div>
        <nav className="sekmeler">
          {SEKMELER.map(([k, ad]) => (
            <button key={k} className={sekme === k ? 'secili' : ''} onClick={() => setSekme(k)}>{ad}</button>
          ))}
        </nav>
      </header>
      <main>
        {sekme === 'genel' && <Genel ozet={ozet} git={setSekme} />}
        {sekme === 'liste' && <Liste />}
        {sekme === 'simulasyon' && <Simulasyon ozet={ozet} />}
        {sekme === 'model' && <Model />}
      </main>
      <footer>Veri: Online Retail II (UCI) · BSM 401 Veri Odaklı Müşteri Analitiği Tasarımı · Elmir Gahramanov</footer>
    </div>
  )
}
