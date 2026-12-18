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

const SILENT_ERRORS = new Set(["aborted"])
const ERROR_MESSAGES = new Map<string, string>([
  ["no-speech", "Didn't catch that. Tap the mic and try again."],
  ["not-allowed", BLOCKED],
  ["service-not-allowed", BLOCKED],
  ["audio-capture", "No microphone found."],
  ["network", "Couldn't reach your browser's speech service. Check your connection, or try Chrome, Edge, or Safari."],
  ["language-not-supported", "Dictation doesn't support your browser's language."],
])
const UNEXPECTED = "Dictation stopped unexpectedly."

export function useDictation(onTranscriptSoFar: (text: string) => void) {
  const [listening, setListening] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const currentSession = useRef<Recognition | null>(null)
  const latest = useRef(onTranscriptSoFar)
  useEffect(() => {
    latest.current = onTranscriptSoFar
  })
  useEffect(
    () => () => {
      const session = currentSession.current
      currentSession.current = null
      session?.abort()
    },
    [],
  )

  // Chrome and Safari only ask for the mic in a secure context.
  const supported = recognitionConstructor() !== undefined && window.isSecureContext

  function start() {
    const Recognizer = recognitionConstructor()
    if (!Recognizer || currentSession.current) return
    const session = new Recognizer()
    session.continuous = true
    session.interimResults = true
    session.lang = navigator.language
    session.onresult = (event) => {
      if (currentSession.current !== session) return
      const words = Array.from(event.results, (result) => result[0].transcript).join(" ")
      latest.current(words.replace(/\s+/g, " ").trim())
    }
    session.onerror = (event) => {
      if (currentSession.current !== session) return
      if (SILENT_ERRORS.has(event.error)) return
      setError(ERROR_MESSAGES.get(event.error) ?? UNEXPECTED)
    }
    session.onend = () => {
      if (currentSession.current !== session) return
      currentSession.current = null
      setListening(false)
    }
    setError(null)
    currentSession.current = session
    session.start()
    setListening(true)
  }

  return {
    supported,
    listening,
    error,
    start,
    stop: () => currentSession.current?.stop(),
    abort: () => {
      const session = currentSession.current
      if (!session) return
      currentSession.current = null
      session.abort()
      setListening(false)
    },
  }
}
