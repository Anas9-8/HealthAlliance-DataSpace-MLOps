import { useEffect, useState } from 'react'
import { Activity, Brain, Database, ExternalLink, RefreshCw, Server } from 'lucide-react'
import { getModelInfo, getServices } from '../api/client'
import type { ModelInfo, ServiceHealth } from '../types'

function Stat({ icon, label, value, note }: { icon: JSX.Element; label: string; value: string; note: string }) {
  return (
    <div className="bg-white rounded-xl p-4 border shadow-sm">
      <div className="flex items-center gap-2 mb-2">{icon}<span className="text-sm text-gray-600">{label}</span></div>
      <p className="text-2xl font-bold text-gray-800">{value}</p>
      <p className="text-xs text-gray-500 mt-1">{note}</p>
    </div>
  )
}

function ServiceCard({ service }: { service: ServiceHealth }) {
  const ok = service.status === 'healthy'
  return (
    <div className={`bg-white rounded-xl p-4 border shadow-sm ${ok ? 'border-green-200' : 'border-red-200'}`}>
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold text-gray-800 text-sm">{service.name}</span>
        <span className={`text-xs font-medium px-2 py-0.5 rounded-full ${ok ? 'bg-green-100 text-green-800' : 'bg-red-100 text-red-800'}`}>
          {ok ? 'Running' : 'Not reachable'}
        </span>
      </div>
      <p className="text-xs text-gray-600 my-2">{service.description}</p>
      {service.docs && (
        <a href={service.docs} target="_blank" rel="noopener noreferrer" className="text-xs text-blue-700 hover:underline inline-flex items-center gap-1">
          Open port {service.port} <ExternalLink size={10} />
        </a>
      )}
    </div>
  )
}

/** Is everything running, how good is the model, and how does it all fit together? */
export default function DashboardPage() {
  const [services, setServices] = useState<ServiceHealth[]>([])
  const [model, setModel] = useState<ModelInfo | null>(null)
  const [checkedAt, setCheckedAt] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = () => {
    setLoading(true)
    Promise.all([getServices(), getModelInfo()])
      .then(([answer, info]) => { setServices(answer.services); setCheckedAt(answer.checked_at); setModel(info); setError('') })
      .catch(() => setError('The status could not be loaded. Is the API running?'))
      .finally(() => setLoading(false))
  }
  useEffect(load, [])

  const running = services.filter((s) => s.status === 'healthy').length

  return (
    <div className="space-y-6 max-w-6xl">
      {error && <p role="alert" className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-md text-sm">{error}</p>}

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Stat icon={<Server size={20} className="text-blue-600" />} label="Services" value={services.length ? `${running} of ${services.length}` : '–'} note="running right now" />
        <Stat icon={<Brain size={20} className="text-green-700" />} label="Quality of the model" value={model?.roc_auc ? model.roc_auc.toFixed(2) : '–'} note="ROC-AUC: 0.5 is guessing, 1 is perfect. This model is weak." />
        <Stat icon={<Database size={20} className="text-purple-700" />} label="Public data" value="101,763" note="hospital stays, one fifth of them only for testing" />
        <Stat icon={<Activity size={20} className="text-orange-700" />} label="Served by" value={model?.model_type ?? '–'} note={model ? `${model.n_estimators} trees, ${model.features.length} inputs` : 'loading'} />
      </div>

      <section>
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-base font-semibold text-gray-800">Services</h2>
          <button onClick={load} disabled={loading} className="flex items-center gap-1.5 text-sm text-blue-700 hover:underline disabled:opacity-60">
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
            {checkedAt ? `Checked ${new Date(checkedAt).toLocaleTimeString()}, check again` : 'Check again'}
          </button>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 lg:grid-cols-4 gap-3">
          {services.map((s) => <ServiceCard key={s.name} service={s} />)}
        </div>
      </section>

      <section className="bg-white rounded-xl border shadow-sm p-5">
        <h2 className="text-base font-semibold text-gray-800">How it is built (BPMN 2.0)</h2>
        <p className="text-sm text-gray-600 mb-4">Fixed rules say what every patient needs. The model only puts the phone calls in order. A person decides.</p>
        <div className="overflow-x-auto"><img src="/plan.svg" alt="Process diagram: from the public data over training and tests to the call list for the staff" className="min-w-[900px] w-full" /></div>
      </section>
    </div>
  )
}
