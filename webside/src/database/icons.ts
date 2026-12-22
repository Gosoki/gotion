import {
  ArrowUpRight, AtSign, CalendarDays, ChartColumn, CheckSquare, CircleChevronDown, CircleDot, ClipboardList, Clock, FileSymlink, GanttChart, Hash, KanbanSquare, LayoutDashboard, LayoutGrid, Link, Link2, List, ListChecks, Map, MapPin,
  MousePointerClick, Paperclip, Phone, Rss, Search, Sigma, Table2, Text, Type, UserRound, UserRoundPen, Fingerprint, History,
} from '@lucide/vue'
import type { PropType, ViewType } from '@/types'

export const VIEW_ICONS: Record<ViewType, any> = { table: Table2, board: KanbanSquare, list: List, gallery: LayoutGrid, calendar: CalendarDays, timeline: GanttChart, chart: ChartColumn, form: ClipboardList, feed: Rss, map: Map, dashboard: LayoutDashboard }
export const PROP_ICONS: Record<PropType, any> = {
  title: Type, text: Text, number: Hash, select: CircleChevronDown, multi_select: ListChecks, status: CircleDot, date: CalendarDays, person: UserRound, files: Paperclip, checkbox: CheckSquare, url: Link, email: AtSign, phone: Phone, place: MapPin,
  relation: ArrowUpRight, rollup: Search, formula: Sigma, page_ref: FileSymlink, backlinks: Link2, unique_id: Fingerprint, button: MousePointerClick, created_time: Clock, created_by: UserRound, updated_time: History, updated_by: UserRoundPen,
}
