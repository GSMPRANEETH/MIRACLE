import { useRef, useState, type FormEvent } from 'react'
import { ArrowUp } from 'lucide-react'
import type { ChatResult } from '../api'
import { measure, readable } from '../lib/format'
import { Button } from './ui/button'
import { Textarea } from './ui/textarea'

export const example = 'Move 800 kg from A3 to Dock 2, urgent, avoid corridor C.'

export type RequestEntry = { id: number; text: string; result?: ChatResult; error?: string }

export function ChatPanel({ pending, disabled, history, onSend }: {
  pending: boolean
  disabled: boolean
  history: RequestEntry[]
  onSend: (text: string) => void
}) {
  const [text, setText] = useState('')
  const [showHistory, setShowHistory] = useState(false)
  const composer = useRef<HTMLTextAreaElement>(null)

  function submit(event?: FormEvent) {
    event?.preventDefault()
    if (!text.trim() || pending || disabled) return
    onSend(text.trim())
    setText('')
    setShowHistory(true)
  }

  return (
    <section className="panel chat-panel" aria-labelledby="chat-heading">
      <div className="panel-heading">
        <div><h2 id="chat-heading">Dispatch a delivery</h2><p>Describe a load in plain English.</p></div>
        <button type="button" className="text-action" onClick={() => { setText(example); composer.current?.focus() }}>Try an example</button>
      </div>
      <form onSubmit={submit} className="composer">
        <Textarea
          ref={composer}
          aria-label="Delivery instruction"
          value={text}
          maxLength={1200}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault()
              submit()
            }
          }}
          placeholder="Move 800 kg from A3 to Dock 2…"
          rows={2}
        />
        <Button type="submit" size="icon" className="send-button" disabled={!text.trim() || pending || disabled} aria-label="Send delivery instruction">
          {pending ? <span className="spinner" /> : <ArrowUp size={18} />}
        </Button>
      </form>
      {history.length > 0 && (
        <details className="dispatch-history" open={showHistory} onToggle={(event) => setShowHistory(event.currentTarget.open)}>
          <summary>Dispatch history <span>{history.length}</span></summary>
          <div aria-live="polite">
            {history.slice(-4).reverse().map(({ id, text: instruction, result, error }) => (
              <div key={id} className="dispatch-entry">
                <p>{instruction}</p>
                {error && <p className="inline-error">{error}</p>}
                {result && <div className="dispatch-result">
                  {result.task && <span>Task {result.task.id} · {readable(result.task.status)}</span>}
                  {result.allocation && <span>{result.allocation.reason || `${result.allocation.vehicle_code ?? result.allocation.code ?? `Forklift ${result.allocation.vehicle_id}`} assigned`}</span>}
                  {result.plan && <span>{measure(result.plan.total_dist ?? result.plan.total_distance_m, ' m')} planned</span>}
                  {result.warnings?.map((warning) => <p key={warning} className="inline-error">{warning}</p>)}
                </div>}
              </div>
            ))}
          </div>
        </details>
      )}
    </section>
  )
}
