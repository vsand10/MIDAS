import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import ConfirmModal from "../../components/Modal/ConfirmModal";
import NewsCard, { NewsCardSkeleton } from "../../components/NewsCard/NewsCard";
import PriceChart from "../../components/PriceChart/PriceChart";
import PriceChange from "../../components/PriceChart/PriceChange";
import { ChangeBadge } from "../../components/StockRow/StockRow";
import { REFRESH_EVERY_MS, useAsync } from "../../hooks/useAsync";
import { getPriceDisplay } from "../../utils/chart";
import {
  NotFoundError,
  addToWatchlist,
  getNews,
  getPriceHistory,
  getStock,
  isInWatchlist,
  removeFromWatchlist,
  getTwitterSentiment,
  getRedditSentiment,
  getInsiders,
  getWhyItMoved,
} from "../../services/stockservice";
import { formatCompact, formatMoneyCompact, formatPrice } from "../../utils/format";
import { comparisonItems, formatChange } from "../WhyMoved/sourceFormat";
import "./StockDetailPage.css";

const TABS = ["Overview", "Why it moved", "News", "Sentiment", "Insiders"];

export default function StockDetailPage() {
  const { symbol } = useParams();
  const navigate = useNavigate();
  const [range, setRange] = useState("1D");
  const [scrub, setScrub] = useState(null);
  const [tab, setTab] = useState("Overview");

  // Price and chart refresh quietly once a minute (see useAsync)
  const live = { refreshMs: REFRESH_EVERY_MS };
  const stock = useAsync(() => getStock(symbol), [symbol], live);
  const history = useAsync(() => getPriceHistory(symbol, range), [symbol, range], live);

  const goBack = () => (window.history.length > 1 ? navigate(-1) : navigate("/home"));

  if (stock.error instanceof NotFoundError) {
    return (
      <main className="page">
        <BackButton onClick={goBack} />
        <div className="stock__not-found">
          <h1>Stock not found</h1>
          <p>We couldn&apos;t find a stock with the symbol “{symbol.toUpperCase()}”.</p>
          <button type="button" className="btn btn--primary" onClick={() => navigate("/search")}>
            Search stocks
          </button>
        </div>
      </main>
    );
  }

  if (stock.error) {
    return (
      <main className="page">
        <BackButton onClick={goBack} />
        <div className="error-state" role="alert">
          Couldn&apos;t load this stock.
          <br />
          <button type="button" onClick={stock.reload}>
            Try again
          </button>
        </div>
      </main>
    );
  }

  const data = stock.data;
  const shown = data
    ? getPriceDisplay({ ...data, value: data.price }, history.data, range, scrub)
    : null;

  return (
    <main className="page stock">
      <BackButton onClick={goBack} />

      {/* ---------- Price header ---------- */}
      {data ? (
        <header className="stock__header">
          <h1 className="stock__name">{data.name}</h1>
          <p className="stock__meta">
            {data.symbol} · {data.sector}
          </p>
          <p className="stock__price">{formatPrice(shown.value)}</p>
          <PriceChange {...shown} />
        </header>
      ) : (
        <header className="stock__header" aria-hidden="true">
          <span className="skeleton" style={{ width: 150, height: 22 }} />
          <span className="skeleton" style={{ width: 90, height: 13, marginTop: 8 }} />
          <span className="skeleton" style={{ width: 130, height: 30, marginTop: 12 }} />
          <span className="skeleton" style={{ width: 160, height: 14, marginTop: 8 }} />
        </header>
      )}

      {/* ---------- Chart ---------- */}
      <section className="stock__chart" aria-label="Price chart">
        {history.error ? (
          <div className="error-state" role="alert">
            Couldn&apos;t load the chart.
            <br />
            <button type="button" onClick={history.reload}>
              Try again
            </button>
          </div>
        ) : (
          <PriceChart
            data={history.data}
            loading={history.loading}
            range={range}
            onRangeChange={setRange}
            onScrub={setScrub}
          />
        )}
      </section>

      {/* ---------- Tabs ---------- */}
      <div className="stock__tabs" role="tablist" aria-label="Stock details">
        {TABS.map((t) => (
          <button
            key={t}
            type="button"
            role="tab"
            id={`tab-${slug(t)}`}
            aria-selected={t === tab}
            aria-controls={`panel-${slug(t)}`}
            className={`stock__tab${t === tab ? " is-active" : ""}`}
            onClick={() => setTab(t)}
          >
            {t}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${slug(tab)}`} aria-labelledby={`tab-${slug(tab)}`}>
        {tab === "Overview" ? (
          <Overview stock={data} />
          
        ) : tab === "Why it moved" ? (
          <WhyPreview symbol={symbol.toUpperCase()} name={data?.name} />
        ) : tab === "News" ? (
          <NewsPreview symbol={symbol.toUpperCase()} />
        ) : tab === "Sentiment" ? (
          data ? (
            <SentimentPanel stock={data} />
          ) : (
            <p>Loading stock details…</p>
          )
        ) : tab === "Insiders" ? (
          <InsidersPanel symbol={symbol.toUpperCase()} />
        ) : (
          <div className="card stock__coming-soon">
            <p>{tab} is coming soon.</p>
          </div>
        )}
      </div>

      {data && <WatchlistButton stock={data} />}
    </main>
  );
}

/** "Why it moved" tab: the AI summary, plus a card that opens the full Why screen */
function WhyPreview({ symbol, name }) {
  const shortName = (name || symbol).replace(
    /,? (Inc\.?|Corp\.?|Corporation|Co\.|Ltd\.?|plc|Group|& Co\.)$/i,
    ""
  );
  // The server saves this result for 30 minutes, so the Why screen reuses it instantly
  const why = useAsync(() => getWhyItMoved(symbol), [symbol]);
  const result = why.data;
  const ok = result?.status === "ok";
  const compare = ok ? comparisonItems(result.comparison) : [];

  return (
    <section className="section stock__section">
      <div className="card stock__ai">
        <div className="stock__ai-header">
          <h2 className="stock__ai-label">AI Summary</h2>
          <span className="stock__ai-badges">
            <span className="stock__ai-badge">AI-generated</span>
            {ok && result.origin === "web" && (
              <span className="stock__ai-badge stock__ai-badge--web">Web search</span>
            )}
          </span>
        </div>
        {why.loading && !result ? (
          <p className="stock__ai-muted" aria-busy="true">
            Writing the summary for {shortName}…
          </p>
        ) : why.error ? (
          <div role="alert">
            <p className="stock__ai-muted">
              {why.error.message || "Couldn't load the explanation."}
            </p>
            <button type="button" className="stock__ai-retry" onClick={why.reload}>
              Try again
            </button>
          </div>
        ) : ok ? (
          <>
            <p className="stock__ai-text">{result.summary}</p>
            {compare.length > 0 && (
              <div className="stock__ai-compare" aria-label="How the market moved today">
                <span className="stock__ai-compare-label">
                  {symbol} {formatChange(result.changePercent)} vs
                </span>
                <ul className="stock__ai-chips">
                  {compare.map((c) => (
                    <li
                      key={c.label}
                      className={`stock__ai-chip ${c.change >= 0 ? "stock__ai-chip--up" : "stock__ai-chip--down"}`}
                    >
                      {c.label} {formatChange(c.change)}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        ) : (
          <p className="stock__ai-muted">
            {result.message || "Not enough information to explain this move"}
          </p>
        )}
      </div>

      <Link
        to={`/stock/${symbol}/why`}
        state={{ name: shortName }}
        className="card stock__why"
      >
        <span className="stock__why-badge">AI</span>
        <span className="stock__why-text">
          <span className="stock__why-title">Why did {shortName} move?</span>
          <span className="stock__why-subtitle">
            See the key drivers, sources and ask the AI follow-up questions
          </span>
        </span>
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
          <path
            d="M9 5l7 7-7 7"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </Link>
    </section>
  );
}
 
/** News tab: the 3 latest articles + a link to the full News screen */
function NewsPreview({ symbol }) {
  const news = useAsync(() => getNews(symbol, 3), [symbol]);

  return (
    <section className="section stock__section">
      <div className="section__header">
        <h2 className="section__title">Latest News</h2>
        <Link to={`/stock/${symbol}/news`} className="section__link">
          See All
        </Link>
      </div>
      {news.loading && !news.data ? (
        <div className="stock__news">
          <NewsCardSkeleton count={3} />
        </div>
      ) : news.error ? (
        <div className="card error-state" role="alert">
          {news.error.message || "Couldn't load the news."}
          <br />
          <button type="button" onClick={news.reload}>
            Try again
          </button>
        </div>
      ) : !news.data.length ? (
        <p className="card empty-state">No recent news for this stock</p>
      ) : (
        <div className="stock__news">
          {news.data.map((a) => (
            <NewsCard key={a.id} article={a} compact />
          ))}
        </div>
      )}
    </section>
  );
}

function Overview({ stock }) {
  if (!stock) {
    return <div className="skeleton" style={{ height: 230, borderRadius: 14 }} />;
  }
  const s = stock.stats;
  const rows = [
    ["Market Cap", formatMoneyCompact(s.marketCap)],
    ["Price-to-Earnings Ratio", s.peRatio?.toFixed(1) ?? "—"],
    ["52-Week Range", `${formatPrice(s.week52Low)} – ${formatPrice(s.week52High)}`],
    ["Avg. Volume", formatCompact(s.avgVolume)],
    ["Earnings per Share", formatPrice(s.eps)],
    ["Dividend Yield", s.dividendYield == null ? "None" : `${s.dividendYield.toFixed(2)}%`],
  ];

  return (
    <>
      <section className="section stock__section">
        <h2 className="section__title">Key Stats</h2>
        <dl className="card stock__stats">
          {rows.map(([label, value]) => (
            <div className="stock__stat" key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="section stock__section">
        <h2 className="section__title">About {stock.name}</h2>
        <p className="stock__about">{stock.about}</p>
      </section>
    </>
  );
}

function WatchlistButton({ stock }) {
  const saved = useAsync(() => isInWatchlist(stock.symbol), [stock.symbol]);
  const [inList, setInList] = useState(null); // local override after add/remove
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const isSaved = inList ?? saved.data;

  const confirm = async () => {
    setBusy(true);
    setError("");
    try {
      if (isSaved) await removeFromWatchlist(stock.symbol);
      else await addToWatchlist(stock.symbol);
      setInList(!isSaved);
      setConfirming(false);
    } catch {
      setError("Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="stock__watch">
        <button
          type="button"
          className={`btn ${isSaved ? "btn--ghost" : "btn--outline"} stock__watch-btn`}
          disabled={saved.loading}
          onClick={() => setConfirming(true)}
        >
          {isSaved ? "✓ In Watchlist" : "+ Add to Watchlist"}
        </button>
        {error && (
          <p className="stock__watch-error" role="alert">
            {error}
          </p>
        )}
      </div>

      <ConfirmModal
        open={confirming}
        title={isSaved ? "Remove from Watchlist?" : "Add to Watchlist?"}
        confirmLabel={isSaved ? "Remove" : "Add"}
        confirmVariant={isSaved ? "danger" : "primary"}
        busy={busy}
        onConfirm={confirm}
        onCancel={() => setConfirming(false)}
      >
        <div className="stock__modal-card">
          <span className="stock__logo" aria-hidden="true">
            {stock.symbol.slice(0, 4)}
          </span>
          <span className="stock__modal-name">
            <strong>{stock.name}</strong>
            <span>{stock.symbol}</span>
          </span>
          <span className="stock__modal-price">
            <strong>{formatPrice(stock.price)}</strong>
            <ChangeBadge value={stock.changePercent} />
          </span>
        </div>
      </ConfirmModal>
    </>
  );
}

function BackButton({ onClick }) {
  return (
    <button type="button" className="back-btn" onClick={onClick}>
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
  );
}

const slug = (s) => s.toLowerCase().replace(/\s+/g, "-");

function SentimentPanel({ stock }) {
  const twitterResult = useAsync(() => getTwitterSentiment(`${stock.symbol} OR (${stock.name})`), [stock.symbol, stock.name]);
  const redditResult = useAsync(() => getRedditSentiment(`${stock.symbol}, ${stock.name}`), [stock.symbol, stock.name]);

  return (
    <section className="section stock__section">
      <SentimentScores
        title={`Twitter sentiment for ${stock.symbol}`}
        result={twitterResult}
      />
      <SentimentScores
        title={`Reddit sentiment for ${stock.symbol}`}
        result={redditResult}
      />
    </section>
  );
}

function SentimentScores({ title, result }) {
  const { data, loading, error, reload } = result;
  const scores = data?.sentiments;
  const labels = ["Negative", "Neutral", "Positive"];

  let content;
  if (loading) {
    content = <p className="header_para">Loading sentiment…</p>;
  } else if (error) {
    content = (
      <div className="error-state" role="alert">
        Couldn't load sentiment.
        <button type="button" onClick={reload}>
          Try again
        </button>
      </div>
    );
  } else if (!Array.isArray(scores) || scores.length !== 3) {
    content = <p className="header_para">{data?.message || "No sentiment scores available."}</p>;
  } else {
    content = scores.map((score, index) => (
      <p className="header_para" key={labels[index]}>
        {labels[index]}: {(score * 100).toFixed(1)}%
      </p>
    ));
  }

  return (
    <section className="card" aria-label={title}>
      <h2 className="header_name">{title}</h2>
      {content}
    </section>
  );
}

const SIGNAL_LABELS = {
  buying: "Net buying",
  selling: "Net selling",
  mixed: "Mixed",
  none: "No activity",
};

/** "Insiders" tab: recent open-market buys and sells by company insiders, with a one-line signal */
function InsidersPanel({ symbol }) {
  const insiders = useAsync(() => getInsiders(symbol), [symbol]);
  const { data } = insiders;

  return (
    <section className="section stock__section" aria-label={`Insider activity for ${symbol}`}>
      <div className="section__header">
        <h2 className="section__title">Insider Activity</h2>
      </div>

      {insiders.loading && !data ? (
        <p className="header_para">Loading insider activity…</p>
      ) : insiders.error ? (
        <div className="card error-state" role="alert">
          Couldn't load insider activity.
          <br />
          <button type="button" onClick={insiders.reload}>
            Try again
          </button>
        </div>
      ) : (
        <>
          <div className="card insiders__summary">
            <span className={`insiders__signal insiders__signal--${data.summary.signal}`}>
              {SIGNAL_LABELS[data.summary.signal]}
            </span>
            <p className="insiders__headline">{data.summary.headline}</p>
            {data.summary.signal !== "none" && (
              <p className="insiders__totals">
                Bought {formatMoneyCompact(data.summary.buyValue)} · Sold{" "}
                {formatMoneyCompact(data.summary.sellValue)}
              </p>
            )}
          </div>

          {data.transactions.length > 0 && (
            <ul className="insiders__list">
              {data.transactions.map((t, i) => (
                <li key={`${t.name}-${t.date}-${i}`} className="card insiders__row">
                  <span className={`insiders__type insiders__type--${t.type}`}>
                    {t.type === "buy" ? "Bought" : "Sold"}
                  </span>
                  <div className="insiders__who">
                    <span className="insiders__name">{t.name}</span>
                    {t.title && <span className="insiders__role">{t.title}</span>}
                  </div>
                  <div className="insiders__amount">
                    <span>{formatCompact(t.shares)} shares</span>
                    <span className="insiders__sub">
                      {t.price != null ? `at ${formatPrice(t.price)}` : "price not reported"}
                    </span>
                  </div>
                  <time className="insiders__date" dateTime={t.date}>
                    {new Date(`${t.date}T00:00:00`).toLocaleDateString("en-US", {
                      month: "short",
                      day: "numeric",
                    })}
                  </time>
                </li>
              ))}
            </ul>
          )}

          <p className="insiders__note">
            Open-market buys and sells reported to the SEC in the last {data.days} days. Filings can
            be a few days late. Insiders sell for many reasons, so this is information, not a
            recommendation.
          </p>
        </>
      )}
    </section>
  );
}
