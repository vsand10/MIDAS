import { useEffect, useState } from "react";
import StockList from "../../components/Stocklist";
import { useAsync } from "../../hooks/useAsync";
import {
  SECTORS,
  addRecentSearch,
  clearRecentSearches,
  getRecentSearches,
  getTrending,
  searchStocks,
} from "../../services/stockservice";
import "./SearchPage.css";

export default function SearchPage() {
  const [query, setQuery] = useState("");
  const [sector, setSector] = useState("All");
  const debouncedQuery = useDebounced(query.trim(), 250);
  const isBrowsing = !debouncedQuery; // nothing typed: show trending for the chosen chip

  const results = useAsync(
    () => (isBrowsing ? Promise.resolve([]) : searchStocks(debouncedQuery, sector)),
    [debouncedQuery, sector]
  );
  const recent = useAsync(() => getRecentSearches(5), []);
  const trending = useAsync(() => getTrending(sector, 5), [sector]);

  // While a new chip loads, don't keep showing the previous chip's stocks
  const trendingState = {
    ...trending,
    data: trending.data?.sector === sector ? trending.data.stocks : null,
  };

  const onSelect = (symbol) => addRecentSearch(symbol);

  const clearRecent = () => {
    clearRecentSearches();
    recent.reload();
  };

  return (
    <main className="page search">
      <h1 className="page-title">Find a Stock</h1>

      <form className="search__bar" role="search" onSubmit={(e) => e.preventDefault()}>
        <label htmlFor="stock-search" className="visually-hidden">
          Search stocks
        </label>
        <svg className="search__icon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
          <circle cx="11" cy="11" r="6.5" fill="none" stroke="currentColor" strokeWidth="2" />
          <path d="M16 16l4 4" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
        <input
          id="stock-search"
          type="search"
          className="search__input"
          placeholder="Search company or ticker"
          autoComplete="off"
          autoCapitalize="characters"
          enterKeyHint="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        {query && (
          <button
            type="button"
            className="search__clear"
            onClick={() => setQuery("")}
            aria-label="Clear search"
          >
            ×
          </button>
        )}
      </form>

      <div className="search__chips" role="group" aria-label="Filter by sector">
        {SECTORS.map((s) => (
          <button
            key={s}
            type="button"
            aria-pressed={s === sector}
            className={`search__chip${s === sector ? " is-active" : ""}`}
            onClick={() => setSector(s)}
          >
            {s}
          </button>
        ))}
      </div>

      {isBrowsing ? (
        <>
          {/* ---------- Recent searches (only on "All") ---------- */}
          {sector === "All" && recent.data?.length > 0 && (
            <section className="section">
              <div className="section__header">
                <h2 className="section__title">Recent Searches</h2>
                <button type="button" className="section__link" onClick={clearRecent}>
                  Clear
                </button>
              </div>
              <StockList state={recent} onSelect={onSelect} />
            </section>
          )}

          {/* ---------- Trending (real prices, ranked by today's move) ---------- */}
          <section className="section" aria-live="polite">
            <div className="section__header search__trending-header">
              <h2 className="section__title">
                {sector === "All" ? "Trending Now" : `Trending in ${sector}`}
              </h2>
            </div>
            <p className="search__subtitle">
              Biggest moves today among popular {sector === "All" ? "" : `${sector} `}stocks
              {trending.data?.sector === sector && ` · ${describeFreshness(trending.data)}`}
            </p>
            <StockList
              state={trendingState}
              onSelect={onSelect}
              skeletonCount={6}
              emptyText="No trending stocks right now."
            />
          </section>
        </>
      ) : (
        /* ---------- Results ---------- */
        <section className="section" aria-live="polite">
          <div className="section__header">
            <h2 className="section__title">Results for “{debouncedQuery}”</h2>
          </div>
          <StockList
            state={results}
            onSelect={onSelect}
            skeletonCount={4}
            emptyText="No stocks match your search."
          />
        </section>
      )}
    </main>
  );
}

/** "Live prices", "Delayed 15 min", or "As of Nov 28 close" */
function describeFreshness({ freshness, asOf }) {
  if (freshness === "realtime") return "Live prices";
  if (freshness === "delayed") return "Delayed 15 min";
  if (!asOf) return "As of the last close";
  const day = new Date(`${asOf}T12:00:00`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
  return `As of ${day} close`;
}

/** Waits until the user stops typing before searching */
function useDebounced(value, delay) {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(id);
  }, [value, delay]);
  return debounced;
}