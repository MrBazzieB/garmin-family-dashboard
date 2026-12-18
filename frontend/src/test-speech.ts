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

export function uninstallSpeech() {
  stopSpeaking()
  delete (window as { speechSynthesis?: unknown }).speechSynthesis
  vi.unstubAllGlobals()
}
