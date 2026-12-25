import { useCallback, useEffect, useState } from 'react'
import { Phone } from 'lucide-react'
import { decide, getFollowup } from '../api/client'
import type { DischargePatient, FollowupPatient } from '../types'

// Six invented patients, the same as on the public demo page.
const PATIENTS: DischargePatient[] = [
  { patient_id: 'A-001', age: 78, gender: 'female', num_conditions: 9, num_medications: 22, recent_encounters: 6, discharge_medications: 8, complex_need: true, home_care: true },
  { patient_id: 'B-002', age: 45, gender: 'male', num_conditions: 4, num_medications: 8, recent_encounters: 0, discharge_medications: 2, complex_need: false, home_care: false },
  { patient_id: 'C-003', age: 66, gender: 'female', num_conditions: 9, num_medications: 17, recent_encounters: 2, discharge_medications: 5, complex_need: false, home_care: false },
  { patient_id: 'D-004', age: 82, gender: 'male', num_conditions: 9, num_medications: 14, recent_encounters: 1, discharge_medications: 6, complex_need: true, home_care: true },
  { patient_id: 'E-005', age: 34, gender: 'female', num_conditions: 3, num_medications: 6, recent_encounters: 0, discharge_medications: 1, complex_need: false, home_care: false },
  { patient_id: 'F-006', age: 71, gender: 'male', num_conditions: 8, num_medications: 25, recent_encounters: 3, discharge_medications: 7, complex_need: false, home_care: false },
]

/** One item with two buttons. Leaving it out needs a reason, because the API refuses it otherwise. */
function Task({ patientId, step, text, source }: { patientId: string; step: string; text: string; source?: string }) {
  const [state, setState] = useState<'open' | 'done' | 'not_needed'>('open')
  const [reason, setReason] = useState('')
  const [error, setError] = useState('')

  async function save(decision: 'done' | 'not_needed') {
    if (decision === 'not_needed' && !reason.trim()) return setError('Please write the reason first.')
    try {
      await decide(patientId, step, decision, reason)
      setState(decision)
      setError('')
    } catch {
      setError('Not saved. Is the API with its database running?')
    }
  }

  return (
    <li className="py-3 border-t text-sm">
      <p className="text-gray-800">{text} {source && <span className="text-gray-500">{source}</span>}</p>
      {state === 'open' ? (
        <div className="mt-2 flex flex-wrap gap-2 items-center">
          <button onClick={() => save('done')} className="px-3 py-1.5 rounded-md bg-emerald-700 text-white font-medium">Done</button>
          <input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} aria-label={`Reason for ${patientId}, ${step}`} placeholder="Reason, if not needed" className="border rounded-md px-2 py-1.5 flex-1 min-w-[10rem]" />
          <button onClick={() => save('not_needed')} className="px-3 py-1.5 rounded-md border font-medium">Not needed</button>
        </div>
      ) : (
        <p className="mt-1 font-medium text-gray-600">{state === 'done' ? 'Done' : `Not needed: ${reason}`}</p>
      )}
      {error && <p role="alert" className="mt-1 text-red-700">{error}</p>}
    </li>
  )
}

export default function FollowupPage() {
  const [capacity, setCapacity] = useState(2)
  const [list, setList] = useState<FollowupPatient[]>([])
  const [error, setError] = useState('')

  const load = useCallback(() => {
    getFollowup(capacity, PATIENTS)
      .then((patients) => { setList(patients); setError('') })
      .catch(() => setError('The list could not be loaded. Is the API running?'))
  }, [capacity])
  useEffect(load, [load])

  return (
    <div className="max-w-4xl space-y-6">
      <p className="text-gray-700">
        Required steps come from fixed rules. The model only puts the extra calls in order. You decide. All patients are invented.
      </p>
      <label className="block text-sm font-medium text-gray-700">
        Calls the team can make today: {capacity}
        <input type="range" min={0} max={PATIENTS.length} value={capacity} onChange={(e) => setCapacity(Number(e.target.value))} className="block w-64 mt-2" />
      </label>
      {error && <p role="alert" className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-md text-sm">{error}</p>}
      {list.map((p) => (
        <section key={p.patient_id} className="bg-white rounded-xl border p-5">
          <h3 className="font-semibold text-gray-900 flex items-center gap-2">
            {p.patient_id}
            {p.call && <span className="inline-flex items-center gap-1 text-sm text-emerald-800"><Phone size={16} /> call</span>}
            <span className="ml-auto text-sm font-normal text-gray-500">score {p.score.toFixed(2)}</span>
          </h3>
          <ul className="mt-3">
            {p.steps.map((s) => <Task key={s.id} patientId={p.patient_id} step={s.id} text={s.text} source={s.source} />)}
            {p.call && <Task patientId={p.patient_id} step="call" text="Extra phone call after discharge" />}
          </ul>
        </section>
      ))}
    </div>
  )
}
