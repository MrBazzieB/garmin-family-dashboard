import { useEffect, useRef, useState } from "react"

// lib.dom has the recognition event and result types but not the recognizer.
interface Recognition {
  continuous: boolean
  interimResults: boolean
  lang: string
  onresult: ((event: SpeechRecognitionEvent) => void) | null
  onerror: ((event: SpeechRecognitionErrorEvent) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}

function recognitionConstructor(): (new () => Recognition) | undefined {
  const w = window as unknown as {
    SpeechRecognition?: new () => Recognition
    webkitSpeechRecognition?: new () => Recognition
  }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition
}

const BLOCKED = "Microphone access is blocked. Allow it in your browser's site settings."

// A null message is an error the user caused and needs no line about.
const ERROR_MESSAGES = new Map<string, string | null>([
  ["aborted", null],
  ["no-speech", "Didn't catch that. Tap the mic and try again."],
  ["not-allowed", BLOCKED],
  ["service-not-allowed", BLOCKED],
  ["audio-capture", "No microphone found."],
  ["network", "Dictation needs an internet connection."],
  ["language-not-supported", "Dictation doesn't support your browser's language."],
])
const UNEXPECTED = "Dictation stopped unexpectedly."

// Speech to text through the browser's recognizer. `onTranscript` receives
// everything heard this session so far, interim words included, on each update.
export function useDictation(onTranscript: (text: string) => void) {
  const [listening, setListening] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // The session in progress. Handlers ignore events once it is no longer
  // current, so a late result from an aborted session changes nothing.
  const active = useRef<Recognition | null>(null)
  const latest = useRef(onTranscript)
  useEffect(() => {
    latest.current = onTranscript
  })
  useEffect(
    () => () => {
      const session = active.current
      active.current = null
      session?.abort()
    },
    [],
  )

  // Chrome and Safari only ask for the mic in a secure context.
  const supported = recognitionConstructor() !== undefined && window.isSecureContext

  function start() {
    const Recognizer = recognitionConstructor()
    if (!Recognizer || active.current) return
    const session = new Recognizer()
    session.continuous = true
    session.interimResults = true
    session.lang = navigator.language
    session.onresult = (event) => {
      if (active.current !== session) return
      const words = Array.from(event.results, (result) => result[0].transcript).join(" ")
      latest.current(words.replace(/\s+/g, " ").trim())
    }
    session.onerror = (event) => {
      if (active.current !== session) return
      const message = ERROR_MESSAGES.get(event.error)
      setError(message === undefined ? UNEXPECTED : message)
    }
    session.onend = () => {
      if (active.current !== session) return
      active.current = null
      setListening(false)
    }
    setError(null)
    active.current = session
    session.start()
    setListening(true)
  }

  return {
    supported,
    listening,
    error,
    start,
    // Finishes the session; results still in flight arrive before it ends.
    stop: () => active.current?.stop(),
    // Ends the session and drops anything still in flight.
    abort: () => {
      const session = active.current
      if (!session) return
      active.current = null
      session.abort()
      setListening(false)
    },
  }
}
