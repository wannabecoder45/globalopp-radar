// Where the site loads its data from.
// GitHub Pages (default): "data/" — the hourly workflow deploys data with the site.
// Cloudflare Pages: point this at your repo's raw data folder so data commits don't
// trigger Cloudflare builds, e.g.
//   "https://raw.githubusercontent.com/<you>/globalopp-radar/main/public/data/"
window.GOR = { dataBase: "data/", refreshMinutes: 10 };
