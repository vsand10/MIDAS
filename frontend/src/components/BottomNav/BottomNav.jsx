import { NavLink } from "react-router-dom";
import { useAuth } from "../../auth/AuthContext";
import "./BottomNav.css";

const ITEMS = [
  { to: "/home", label: "Home", icon: HomeIcon },
  { to: "/search", label: "Search", icon: SearchIcon },
  { to: "/watchlist", label: "Watchlist", icon: HeartIcon },
  { to: "/profile", label: "Profile", icon: PersonIcon },
];

const MAX_BADGE = 9; // more than this shows as "9+"

export default function BottomNav() {
  const { unreadAlerts } = useAuth();

  return (
    <nav className="bottom-nav" aria-label="Main">
      {ITEMS.map(({ to, label, icon: Icon }) => {
        // Only the Watchlist tab has a badge: new alerts the user has not seen yet
        const unread = to === "/watchlist" ? unreadAlerts : 0;
        return (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) => `bottom-nav__item${isActive ? " is-active" : ""}`}
          >
            {({ isActive }) => (
              <>
                <span className="bottom-nav__icon">
                  <Icon />
                  {/* Hidden on the Watchlist itself, where the alerts are already visible */}
                  {unread > 0 && !isActive && (
                    <>
                      <span className="bottom-nav__badge" aria-hidden="true">
                        {unread > MAX_BADGE ? `${MAX_BADGE}+` : unread}
                      </span>
                      <span className="bottom-nav__sr">
                        {unread} new {unread === 1 ? "alert" : "alerts"}
                      </span>
                    </>
                  )}
                </span>
                <span>{label}</span>
              </>
            )}
          </NavLink>
        );
      })}
    </nav>
  );
}

const iconProps = {
  width: 22,
  height: 22,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.9,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
};

function HomeIcon() {
  return (
    <svg {...iconProps}>
      <path d="M4 11l8-6.5 8 6.5" />
      <path d="M6 9.5V19a1 1 0 0 0 1 1h3.5v-5h3v5H17a1 1 0 0 0 1-1V9.5" />
    </svg>
  );
}

function SearchIcon() {
  return (
    <svg {...iconProps}>
      <circle cx="11" cy="11" r="6.5" />
      <path d="M16 16l4 4" />
    </svg>
  );
}

function HeartIcon() {
  return (
    <svg {...iconProps}>
      <path d="M12 19.5s-7.5-4.6-7.5-10A4.3 4.3 0 0 1 12 7a4.3 4.3 0 0 1 7.5 2.5c0 5.4-7.5 10-7.5 10z" />
    </svg>
  );
}

function PersonIcon() {
  return (
    <svg {...iconProps}>
      <circle cx="12" cy="8.5" r="3.5" />
      <path d="M5 20a7 7 0 0 1 14 0" />
    </svg>
  );
}