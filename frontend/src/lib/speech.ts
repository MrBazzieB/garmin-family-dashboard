import { useSyncExternalStore } from "react"

const FENCE = /^(```|~~~)/
const HEADING = /^#{1,6}\s+(.*?)(\s+#+)?$/
const RULE = /^([-*_])(\s*\1){2,}$/
const TABLE_DELIMITER = /^[|\s:-]+$/
const LIST_ITEM = /^(?:[-*+]|\d+[.)])\s+(.*)$/
const UNDERSCORE_EMPHASIS = /(^|\W)_{1,3}(?=\S)([^_]*?\S)_{1,3}(?!\w)/g

function stripInlineMarkdown(text: string): string {
  return text
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/`+([^`]*)`+/g, "$1")
    .replace(/\*{1,3}(?=\S)([^*]*?\S)\*{1,3}/g, "$1")
    .replace(UNDERSCORE_EMPHASIS, "$1$2")
    .replace(/~~(.+?)~~/g, "$1")
    .replace(/\*{2,}/g, "")
    .replace(/\s+/g, " ")
    .trim()
}

export function toSpeech(markdown: string): string[] {
  const chunks: string[] = []
  let paragraph: string[] = []
  let fenced = false

  const flush = () => {
    const text = stripInlineMarkdown(paragraph.join(" "))
    if (text) chunks.push(text)
    paragraph = []
  }
  const own = (text: string) => {
    flush()
    paragraph.push(text)
    flush()
  }

  for (const raw of markdown.split("\n")) {
    const trimmed = raw.trim()
    if (FENCE.test(trimmed)) {
      flush()
      fenced = !fenced
      continue
    }
    if (fenced) {
      if (trimmed) chunks.push(trimmed)
      continue
    }
    const line = trimmed.replace(/^(>\s*)+/, "")
    if (!line || RULE.test(line) || (line.includes("|") && TABLE_DELIMITER.test(line))) {
      flush()
      continue
    }
    const heading = HEADING.exec(line)
    if (heading) {
      own(heading[1])
      continue
    }
    if (line.startsWith("|")) {
      own(
        line
          .replace(/^\||\|$/g, "")
          .split("|")
          .map((cell) => cell.trim())
          .filter(Boolean)
          .join(", "),
      )
      continue
    }
    const item = LIST_ITEM.exec(line)
    if (item) {
      flush()
      paragraph.push(item[1])
      continue
    }
    paragraph.push(line)
  }
  flush()
  return chunks
}

let readingMarkdown: string | null = null
// Bumped by every speak() and stopSpeaking(). cancel() makes the browser fire
// end/error on the previous utterances, and those must not clear what the next
// speak() just started.
let session = 0
const listeners = new Set<() => void>()

function setReading(next: string | null) {
  readingMarkdown = next
  listeners.forEach((listener) => listener())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function canSpeak(): boolean {
  return "speechSynthesis" in window && typeof SpeechSynthesisUtterance !== "undefined"
}

export function speak(markdown: string): void {
  if (!canSpeak()) return
  const mine = ++session
  window.speechSynthesis.cancel()
  const chunks = toSpeech(markdown)
  if (chunks.length === 0) {
    setReading(null)
    return
  }
  setReading(markdown)
  chunks.forEach((chunk, i) => {
    const utterance = new SpeechSynthesisUtterance(chunk)
    utterance.lang = navigator.language
    if (i === chunks.length - 1) {
      const done = () => {
        if (session === mine) setReading(null)
      }
      utterance.onend = done
      utterance.onerror = done
    }
    window.speechSynthesis.speak(utterance)
  })
}

export function stopSpeaking(): void {
  if (readingMarkdown === null) return
  session++
  window.speechSynthesis.cancel()
  setReading(null)
}

// iOS Safari only lets speak() run from a tap, so a reply that arrives later
// needs the page to have spoken once inside the tap.
export function unlockSpeech(): void {
  if (!canSpeak()) return
  window.speechSynthesis.speak(new SpeechSynthesisUtterance(""))
}

export function useSpeaking(): string | null {
  return useSyncExternalStore(subscribe, () => readingMarkdown, () => null)
}
