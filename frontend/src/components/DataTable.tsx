import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import type { Series } from "@/lib/api"

export function DataTable({ series }: { series: Series[] }) {
  const dates = [...new Set(series.flatMap((s) => s.points.map((p) => p.date)))].sort()
  return (
    <div className="max-h-[400px] overflow-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Date</TableHead>
            {series.map((s) => (
              <TableHead key={s.metric} className="text-right">
                {s.label} {s.unit ? `(${s.unit})` : ""}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {dates.map((date) => (
            <TableRow key={date}>
              <TableCell className="tabular-nums">{date}</TableCell>
              {series.map((s) => {
                const value = s.points.find((p) => p.date === date)?.value
                return (
                  <TableCell key={s.metric} className="text-right tabular-nums">
                    {value === null || value === undefined
                      ? "—"
                      : Number(value.toFixed(2)).toLocaleString()}
                  </TableCell>
                )
              })}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}
