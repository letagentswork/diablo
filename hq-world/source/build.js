// Builds a Diablo HQ variant: one static folder (index.html + assets/) that works from any path, GitHub Pages
// under /guides/hq/ included, and even straight from disk: the app and three.js are bundled into the page by
// esbuild, so the only other files are the fonts, icons and licenses (relative paths).
//
//   node build.js <variant> [--out <folder>]
//     <variant>: a file in variants/ (variants/v1.js -> "v1"); it defines HQ_VARIANT_DEF (see VARIANTS.md).
//                Without one the base defaults are built into dist/.
//     --out:     where to write (default: ../<variant>, next to this folder; dist/ for the base).
//
// Based on Skyborne's page/build.js (Apache-2.0); modified by Let Agents Work.
const fs = require('fs');
const path = require('path');
const esbuild = require('esbuild');
const here = (...p) => path.join(__dirname, ...p);
const mod = (...p) => here('node_modules', ...p);

const args = process.argv.slice(2);
const outAt = args.indexOf('--out');
const variant = args.find((a, i) => !a.startsWith('--') && args[i - 1] !== '--out') || '';
const OUT = path.resolve(outAt > -1 ? args[outAt + 1] : variant ? here('..', variant) : here('dist'));
if ([here(), here('src'), here('..')].includes(OUT) || fs.existsSync(path.join(OUT, 'build.js'))) throw new Error(`refusing to write into ${OUT}: it holds sources`);

// order matters: later files use what earlier ones define
const ORDER = ['00-config.js', '01-core.js', '02-world.js', '02c-models.js', '03a-blocks.js', '03-district.js', '03b-transit.js', '04-robot.js', '05-city.js', '05b-detail.js', '06-ui.js', '07-diablo.js'];
const FONTS = [
  { family: 'Space Grotesk', pkg: 'space-grotesk', file: 'space-grotesk' },
  { family: 'JetBrains Mono', pkg: 'jetbrains-mono', file: 'jetbrains-mono' },
];
const SUBSETS = ['latin', 'latin-ext'];

const write = (file, data) => { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, data); };
const copy = (from, to) => { fs.mkdirSync(path.dirname(to), { recursive: true }); fs.copyFileSync(from, to); };

let variantSrc = 'const HQ_VARIANT_DEF = {};\n';
if (variant) {
  const vf = here('variants', variant + '.js');
  if (!fs.existsSync(vf)) throw new Error(`no variants/${variant}.js`);
  variantSrc = fs.readFileSync(vf, 'utf8');
  if (!/const\s+HQ_VARIANT_DEF\s*=/.test(variantSrc)) throw new Error(`variants/${variant}.js must define const HQ_VARIANT_DEF`);
}
const title = (/@title\s+(.+)/.exec(variantSrc) || [])[1]?.trim() || 'Diablo HQ · Let Agents Work';
const app = variantSrc + '\n' + ORDER.map((f) => fs.readFileSync(here('src', f), 'utf8')).join('\n');

const three = JSON.parse(fs.readFileSync(mod('three', 'package.json'), 'utf8'));
if (three.version !== '0.170.0') throw new Error(`three ${three.version} installed; the page is built for 0.170.0 (run npm ci)`);
const bundle = esbuild.buildSync({
  stdin: { contents: app, resolveDir: here(), sourcefile: 'diablo-hq.js', loader: 'js' },
  bundle: true, format: 'esm', minify: true, target: ['es2022'], write: false, legalComments: 'eof', logLevel: 'warning',
}).outputFiles[0].text.replace(/<\/script/gi, '<\\/script');

for (const name of ['index.html', 'assets', 'LICENSE', 'NOTICE']) fs.rmSync(path.join(OUT, name), { recursive: true, force: true });
const ASSETS = path.join(OUT, 'assets');
const faces = [];
for (const f of FONTS) {
  const css = fs.readFileSync(mod('@fontsource-variable', f.pkg, 'wght.css'), 'utf8');
  for (const sub of SUBSETS) {
    const file = `${f.file}-${sub}-wght-normal.woff2`;
    const block = css.split('@font-face').find((b) => b.includes(`/${file})`));
    if (!block) throw new Error(`no ${file} in @fontsource-variable/${f.pkg}`);
    const weight = /font-weight:\s*([^;]+);/.exec(block)[1].trim();
    const range = /unicode-range:\s*([^;]+);/.exec(block)[1].trim();
    copy(mod('@fontsource-variable', f.pkg, 'files', file), path.join(ASSETS, 'fonts', file));
    faces.push(`@font-face{font-family:'${f.family}';font-style:normal;font-display:swap;font-weight:${weight};`
      + `src:url(./assets/fonts/${file}) format('woff2');unicode-range:${range}}`);
  }
  copy(mod('@fontsource-variable', f.pkg, 'LICENSE'), path.join(ASSETS, 'licenses', `${f.family.replace(/ /g, '')}-OFL.txt`));
}
copy(mod('three', 'LICENSE'), path.join(ASSETS, 'licenses', 'three.js-LICENSE.txt'));
copy(here('LICENSE'), path.join(ASSETS, 'licenses', 'Skyborne-LICENSE-Apache-2.0.txt'));
copy(here('LICENSE'), path.join(OUT, 'LICENSE'));
copy(here('NOTICE'), path.join(OUT, 'NOTICE'));
for (const f of ['icon.svg', 'icon-32.png', 'apple-touch-icon.png']) copy(here('src', 'icons', f), path.join(ASSETS, 'icons', f));

const body = fs.readFileSync(here('src', 'page.html'), 'utf8').replace('/*APP*/', () => bundle);
const html = '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">\n'
  + '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">\n'
  + '<meta name="robots" content="noindex,nofollow">\n<meta name="theme-color" content="#0A0A0A">\n'
  + '<link rel="icon" href="./assets/icons/icon-32.png" sizes="32x32" type="image/png">\n'
  + '<link rel="icon" href="./assets/icons/icon.svg" type="image/svg+xml">\n'
  + '<link rel="apple-touch-icon" href="./assets/icons/apple-touch-icon.png">\n'
  + `<title>${title}</title>\n`
  + '<!-- Diablo HQ world is based on Skyborne by Mirza Ishraq Yeahia (Apache-2.0, https://github.com/ishraq21/skyborne). Modified by Let Agents Work. See NOTICE. -->\n'
  + '<style>\n' + faces.join('\n') + '\nbody{margin:0;background:#9fc3dd}[hidden]{display:none!important}\n</style>\n'
  + '</head><body>\n' + body + '\n</body></html>\n';
write(path.join(OUT, 'index.html'), html);

const size = (dir) => fs.readdirSync(dir, { withFileTypes: true }).reduce((n, e) => n + (e.isDirectory() ? size(path.join(dir, e.name)) : fs.statSync(path.join(dir, e.name)).size), 0);
const kb = (n) => (n / 1024).toFixed(0) + ' KB';
const gz = require('zlib').gzipSync(html).length;
console.log(`built ${variant || 'base'} into ${OUT}: index.html ${kb(html.length)} (${kb(gz)} gzipped), assets ${kb(size(ASSETS))}, total ${kb(size(OUT))}`);
