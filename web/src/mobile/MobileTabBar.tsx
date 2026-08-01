// Bottom navigation for the mobile shell: which panel group the sheet shows.

export type MobileTab = "selection" | "research" | "empire" | "messages";

const TABS: { id: MobileTab; label: string; icon: string }[] = [
  { id: "selection", label: "Select", icon: "◎" },
  { id: "research", label: "Research", icon: "⚛" },
  { id: "empire", label: "Empire", icon: "⚑" },
  { id: "messages", label: "Messages", icon: "✉" },
];

export function MobileTabBar({
  tab,
  onTab,
  unread,
}: {
  tab: MobileTab;
  onTab: (tab: MobileTab) => void;
  unread: number;
}) {
  return (
    <nav className="tab-bar">
      {TABS.map((t) => (
        <button
          key={t.id}
          className={t.id === tab ? "tab active" : "tab"}
          aria-current={t.id === tab ? "page" : undefined}
          onClick={() => onTab(t.id)}
        >
          <span className="tab-icon" aria-hidden="true">
            {t.icon}
            {t.id === "messages" && unread > 0 && (
              <span className="tab-badge">{unread > 99 ? "99+" : unread}</span>
            )}
          </span>
          <span className="tab-label">{t.label}</span>
        </button>
      ))}
    </nav>
  );
}
