import type { User } from "@/lib/api"

export default function Dashboard({ user }: { user: User }) {
  return <div>{user.display_name ?? user.username}</div>
}
