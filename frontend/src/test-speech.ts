import { vi } from "vitest"
import { stopSpeaking } from "@/lib/speech"

// Browser speech fakes for tests. jsdom has neither speech synthesis nor
// recognition, so each test installs what it needs and removes it afterwards.

class FakeUtterance {
  text: string
  lang = ""
  onend: (() => void) | null = null
  onerror: (() => void) | null = null
  constructor(text = "") {
    this.text = text
  }
}

export function installSpeechSynthesis() {
  const queue: FakeUtterance[] = []
  const synthesis = {
    // Every utterance's text, in the order it was queued.
    spoken: [] as string[],
    cancels: 0,
    speak(utterance: FakeUtterance) {
      synthesis.spoken.push(utterance.text)
      queue.push(utterance)
    },
    // Browsers report the dropped utterances asynchronously, after cancel().
    cancel() {
      synthesis.cancels++
      const dropped = queue.splice(0)
      queueMicrotask(() => dropped.forEach((u) => u.onerror?.()))
    },
    // Playback of everything queued runs to its end.
    finish() {
      queue.splice(0).forEach((u) => u.onend?.())
    },
  }
  Object.defineProperty(window, "speechSynthesis", { value: synthesis, configurable: true })
  vi.stubGlobal("SpeechSynthesisUtterance", FakeUtterance)
  return synthesis
}

class FakeRecognition {
  static instances: FakeRecognition[] = []
  continuous = false
  interimResults = false
  lang = ""
  onresult: ((event: SpeechRecognitionEvent) => void) | null = null
  onerror: ((event: SpeechRecognitionErrorEvent) => void) | null = null
  onend: (() => void) | null = null
  stopped = false
  aborted = false
  constructor() {
    FakeRecognition.instances.push(this)
  }
  start() {}
  stop() {
    this.stopped = true
  }
  abort() {
    this.aborted = true
  }
  // One recognition result per segment, as Chrome reports them: the later
  // ones carry their own leading space.
  say(...segments: string[]) {
    const results = segments.map((transcript) => [{ transcript }])
    this.onresult?.({ resultIndex: 0, results } as unknown as SpeechRecognitionEvent)
  }
  fail(error: string) {
    this.onerror?.({ error } as SpeechRecognitionErrorEvent)
  }
  end() {
    this.onend?.()
  }
}

// `prefixed` is Safari's webkitSpeechRecognition; `secure: false` is a plain
// HTTP page.
export function installRecognition({ secure = true, prefixed = false } = {}) {
  FakeRecognition.instances = []
  const w = window as unknown as Record<string, unknown>
  w[prefixed ? "webkitSpeechRecognition" : "SpeechRecognition"] = FakeRecognition
  Object.defineProperty(window, "isSecureContext", { value: secure, configurable: true })
  return FakeRecognition
}

export function uninstallSpeech() {
  stopSpeaking()
  const w = window as unknown as Record<string, unknown>
  delete w.speechSynthesis
  delete w.SpeechRecognition
  delete w.webkitSpeechRecognition
  delete w.isSecureContext
  vi.unstubAllGlobals()
}
