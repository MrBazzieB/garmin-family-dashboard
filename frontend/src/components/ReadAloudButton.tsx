import { Square, Volume2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { canSpeak, speak, stopSpeaking, useSpeaking } from "@/lib/speech"

// Reads one coach reply aloud, or stops it while it plays.
export function ReadAloudButton({ text }: { text: string }) {
  const reading = useSpeaking() === text
  if (!canSpeak()) return null

  return (
    <div className="mt-1 flex justify-end">
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        aria-label={reading ? "Stop reading" : "Read aloud"}
        onClick={() => (reading ? stopSpeaking() : speak(text))}
      >
        {reading ? <Square /> : <Volume2 />}
      </Button>
    </div>
  )
}
