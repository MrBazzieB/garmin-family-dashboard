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
  const total = Math.round(1000 / avgSpeedMps)
  const m = Math.floor(total / 60)
  const s = total % 60
  return `${m}:${String(s).padStart(2, "0")}`
}

function splitTime(seconds: number | null) {
  if (!seconds) return "—"
  const total = Math.round(seconds)
  const m = Math.floor(total / 60)
  const s = total % 60
  return `${m}:${String(s).padStart(2, "0")}`
}

export function SplitsTable({ splits }: { splits: SplitRow[] }) {
  // Indoor/strength activities carry a recorded 0.0 speed (not null), so any
  // zero-distance-only split set is suppressed — a one-row all-dash table is
  // noise and the raw_json still holds everything for later features.
  if (!splits.some((s) => (s.distance_m ?? 0) > 0)) return null
  const hasPower = splits.some((s) => s.avg_power != null)
  return (
    <section>
      <p className="mb-2 text-sm font-semibold">Splits</p>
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
