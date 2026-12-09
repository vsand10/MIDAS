import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import NewsCard, { NewsCardSkeleton } from "../../components/NewsCard/NewsCard";
import { useAsync } from "../../hooks/useAsync";
import { getNews, getStock, searchNews } from "../../services/stockservice";
import "./NewsPage.css";

// A search always shows its loading state for at least this long, even when the server
// answers instantly from its cache, so pressing Enter visibly does something
const MIN_SEARCH_MS = 600;

/** Full news list for one stock: /stock/:symbol/news */
export default function NewsPage() {
  const { symbol } = useParams();
  const sym = symbol.toUpperCase();
  const navigate = useNavigate();
  const [query, setQuery] = useState("");   // what gets typed in the box
  const [submitted, setSubmitted] = useState("");   // what gets searched on enter
  const [searchRun, setSearchRun] = useState(0); // goes up on every Enter, so repeating a search re-runs it

  const news = useAsync(() => getNews(sym, 30), [sym]);
  // Only used for the title and the ticker pill; the page still works without it
  const stock = useAsync(() => getStock(sym).catch(() => null), [sym]);

  // The search runs on the server when Enter is pressed, not on every keystroke
  const search = useAsync(
    () =>
      submitted
        ? Promise.all([
            searchNews(sym, submitted),
            new Promise((resolve) => setTimeout(resolve, MIN_SEARCH_MS)),
          ]).then(([result]) => result)
        : Promise.resolve(null),
    [sym, submitted, searchRun]
  );
  const searching = Boolean(submitted);
  const active = searching ? search : news;
  const articles = searching ? (search.data?.articles ?? []) : (news.data ?? []);

  const busy = searching && search.loading; // a search is running (the Google part takes a few seconds)

  const onSubmit = (e) => {
    e.preventDefault();
    e.currentTarget.querySelector("input")?.blur(); // stops the flashing cursor and closes the phone keyboard
    setSubmitted(query.trim().length >= 2 ? query.trim() : "");
    setSearchRun((n) => n + 1);
  };
  const onChange = (e) => {
    setQuery(e.target.value);
    if (!e.target.value.trim()) setSubmitted(""); // clearing the box restores the full list
  };

  const name = stock.data ? shortName(stock.data.name) : sym;
  const goBack = () => (window.history.length > 1 ? navigate(-1) : navigate(`/stock/${sym}`));

  return (
    <main className="page news">
      <button type="button" className="back-btn" onClick={goBack}>
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
          <path
            d="M15 5l-7 7 7 7"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
        Back
      </button>

      <h1 className="page-title news__title">{name} News</h1>

      <form className="news__search" role="search" onSubmit={onSubmit}>
        <label htmlFor="news-search" className="visually-hidden">
          Search news
        </label>
        <svg className="news__search-icon" viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="11" cy="11" r="6.5" fill="none" stroke="currentColor" strokeWidth="2" />
          <path d="M16 16l4 4" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
        <input
          id="news-search"
          type="search"
          className="news__search-input"
          placeholder="Search news, then press Enter..."
          autoComplete="off"
          value={query}
          onChange={onChange}
          aria-busy={busy}
        />
        {busy && <span className="news__spinner" role="status" aria-label="Searching" />}
      </form>

      <section className="section" aria-live="polite">
        <div className="section__header">
          <h2 className="section__title">{searching ? `Results for “${submitted}”` : "Recent Events"}</h2>
        </div>

        {searching && search.data && !search.data.webSearched && (
          <p className="news__note">
            Google search wasn't available, so these are matches from MIDAS's news feed only.
          </p>
        )}

        {busy && (
          <p className="news__note news__note--busy" role="status">
            Searching MIDAS news and the web...
          </p>
        )}

        {(active.loading && !active.data) || busy ? (
          <div className="news__list">
            <NewsCardSkeleton count={4} />
          </div>
        ) : active.error ? (
          <div className="card error-state" role="alert">
            {active.error.message || "Couldn't load the news."}
            <br />
            <button type="button" onClick={active.reload}>
              Try again
            </button>
          </div>
        ) : articles.length === 0 ? (
          <p className="card empty-state">
            {searching ? "No articles found" : "No recent news for this stock"}
          </p>
        ) : (
          <div className="news__list">
            {articles.map((a) => (
              <NewsCard
                key={a.id}
                article={a}
                symbol={sym}
                changePercent={stock.data?.changePercent}
              />
            ))}
          </div>
        )}
      </section>
    </main>
  );
}

/** "Apple Inc." -> "Apple" for the page title */
function shortName(name) {
  return name.replace(/,? (Inc\.?|Corp\.?|Corporation|Co\.|Ltd\.?|plc|Group|& Co\.)$/i, "");
}