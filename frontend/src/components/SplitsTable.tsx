import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import type { SplitRow } from "@/lib/api"

function pace(avgSpeedMps: number | null) {
  if (!avgSpeedMps || avgSpeedMps <= 0) return "—"
  const secondsPerKm = 1000 / avgSpeedMps
  const m = Math.floor(secondsPerKm / 60)
  const s = Math.round(secondsPerKm % 60)
  return `${m}:${String(s).padStart(2, "0")}`
}

function splitTime(seconds: number | null) {
  if (!seconds) return "—"
  const m = Math.floor(seconds / 60)
  const s = Math.round(seconds % 60)
  return `${m}:${String(s).padStart(2, "0")}`
}

export function SplitsTable({ splits }: { splits: SplitRow[] }) {
  // Indoor activities carry one 0-distance lap; a one-row all-dash table is
  // noise. Render only when at least one split covers distance OR has a
  // recorded speed (strength splits with HR but no GPS still have speed=0,
  // not null; a null speed means truly no movement data).
  if (!splits.some((s) => (s.distance_m ?? 0) > 0) && splits.every((s) => s.avg_speed_mps == null)) return null
  const hasPower = splits.some((s) => s.avg_power != null)
  return (
    <section>
      <p className="mb-2 text-xs font-semibold">Splits</p>
      <div className="max-h-[400px] overflow-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Split</TableHead>
              <TableHead className="text-right">km</TableHead>
              <TableHead className="text-right">Time</TableHead>
              <TableHead className="text-right">Pace</TableHead>
              <TableHead className="text-right">Avg HR</TableHead>
              {hasPower && <TableHead className="text-right">Power</TableHead>}
              <TableHead className="text-right">Elev</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {splits.map((s) => (
              <TableRow key={s.split_index}>
                <TableCell className="tabular-nums">{s.split_index}</TableCell>
                <TableCell className="text-right tabular-nums">
                  {s.distance_m ? (s.distance_m / 1000).toFixed(2) : "—"}
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {splitTime(s.moving_duration_seconds ?? s.duration_seconds)}
                </TableCell>
                <TableCell className="text-right tabular-nums">{pace(s.avg_speed_mps)}</TableCell>
                <TableCell className="text-right tabular-nums">{s.avg_hr ?? "—"}</TableCell>
                {hasPower && (
                  <TableCell className="text-right tabular-nums">
                    {s.avg_power != null ? `${Math.round(s.avg_power)} W` : "—"}
                  </TableCell>
                )}
                <TableCell className="text-right tabular-nums">
                  {s.elevation_gain_m != null ? `${Math.round(s.elevation_gain_m)} m` : "—"}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </section>
  )
}
