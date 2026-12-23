import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { Link } from "react-router"
import { AccountSettings } from "@/components/AccountSettings"
import { AppHeader } from "@/components/AppHeader"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  fetchCoachSettings,
  fetchProfile,
  saveCoachSettings,
  testCoachConnection,
} from "@/lib/api"

const PREFILL: Record<string, [string, string]> = {
  anthropic: ["https://api.anthropic.com", "claude-opus-5"],
  openai_compatible: ["https://api.openai.com/v1", ""],
  local: ["http://host.docker.internal:8081/v1", ""],
}

export default function Settings() {
  const queryClient = useQueryClient()
  const settings = useQuery({ queryKey: ["coachSettings"], queryFn: fetchCoachSettings })
  const profile = useQuery({ queryKey: ["profile"], queryFn: fetchProfile })
  const [provider, setProvider] = useState("")
  const [apiUrl, setApiUrl] = useState("")
  const [model, setModel] = useState("")
  const [apiKey, setApiKey] = useState("")
  const [thinkingDisabled, setThinkingDisabled] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const [testResult, setTestResult] = useState<string | null>(null)
  const locked = settings.data?.locked ?? false

  if (settings.data && !loaded) {
    setLoaded(true)
    setProvider(settings.data.provider ?? "")
    setApiUrl(settings.data.api_url ?? "")
    setModel(settings.data.model ?? "")
    setThinkingDisabled(settings.data.thinking === "disabled")
  }

  // DeepSeek-style request field; only openai_compatible/local endpoints
  // understand it, so anthropic never sees the option or sends it.
  const showThinking = provider === "openai_compatible" || provider === "local"
  const thinkingBody = showThinking && thinkingDisabled ? { thinking: "disabled" as const } : {}

  function changeProvider(next: string) {
    setProvider(next)
    const prefill = PREFILL[next]
    if (prefill) {
      setApiUrl(prefill[0])
      setModel(prefill[1])
    }
  }

  const test = useMutation({
    mutationFn: () =>
      testCoachConnection({
        provider,
        api_url: apiUrl,
        model,
        ...(apiKey ? { api_key: apiKey } : {}),
        ...thinkingBody,
      }),
    onMutate: () => setTestResult(null),
    onSuccess: (r) => setTestResult(r.ok ? "✓ Connected" : r.error ?? "failed"),
    onError: (e) => setTestResult(e instanceof Error ? e.message : "failed"),
  })

  const save = useMutation({
    mutationFn: () =>
      saveCoachSettings({
        provider,
        api_url: apiUrl,
        model,
        ...(apiKey ? { api_key: apiKey } : {}),
        ...thinkingBody,
      }),
    onSuccess: () => {
      setApiKey("")
      queryClient.invalidateQueries({ queryKey: ["coachSettings"] })
    },
  })

  return (
    <div className="min-h-screen">
      <AppHeader title="Settings" />
      <div className="mx-auto max-w-xl space-y-4 p-4 sm:p-6">
      <Card>
        <CardHeader>
          <CardTitle>AI Coach</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {locked && (
            <p className="text-sm text-[var(--color-ink-secondary)]">
              The AI Coach is set up by the admin for everyone on this server.
            </p>
          )}
          <fieldset disabled={locked} className="space-y-3">
            <div className="space-y-1">
              <Label htmlFor="provider">Provider</Label>
              <select
                id="provider"
                className="w-full rounded-md border bg-transparent px-3 py-2 text-sm"
                value={provider}
                onChange={(e) => changeProvider(e.target.value)}
              >
                <option value="">Not configured</option>
                <option value="anthropic">Anthropic</option>
                <option value="openai_compatible">OpenAI-compatible</option>
                <option value="local">Local (llama.cpp / Ollama)</option>
              </select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="api-url">API URL</Label>
              <Input id="api-url" value={apiUrl} onChange={(e) => setApiUrl(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label htmlFor="model">Model</Label>
              <Input
                id="model"
                value={model}
                onChange={(e) => setModel(e.target.value)}
                placeholder="e.g. gemma — required"
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="api-key">API key</Label>
              <Input
                id="api-key"
                type="password"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={settings.data?.configured ? "(unchanged)" : ""}
              />
            </div>
            {showThinking && (
              <div className="flex items-center gap-2">
                <input
                  id="thinking"
                  type="checkbox"
                  checked={thinkingDisabled}
                  onChange={(e) => setThinkingDisabled(e.target.checked)}
                />
                <Label htmlFor="thinking">Disable model thinking (DeepSeek)</Label>
              </div>
            )}
          </fieldset>
          {!locked && (
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                disabled={!provider || !apiUrl.trim() || !model.trim() || test.isPending}
                onClick={() => test.mutate()}
              >
                {test.isPending ? "Testing…" : "Test connection"}
              </Button>
              <Button disabled={!provider || !apiUrl.trim() || !model.trim() || save.isPending} onClick={() => save.mutate()}>
                {save.isPending ? "Saving…" : "Save"}
              </Button>
              {save.isSuccess && <span className="text-sm">Saved</span>}
            </div>
          )}
          {/* Uses the mutation's returned settings, not the settings query, so this
              can't flicker into view while ["coachSettings"] refetches after save. */}
          {save.isSuccess && save.data?.configured && profile.data && !profile.data.ai_text && (
            <p className="text-sm">
              Next:{" "}
              <Link to="/profile" className="underline underline-offset-4">
                build your athlete profile
              </Link>{" "}
              so the coach knows who it's advising.
            </p>
          )}
          {testResult && <p className="text-sm">{testResult}</p>}
        </CardContent>
      </Card>
      <AccountSettings />
      </div>
    </div>
  )
}
