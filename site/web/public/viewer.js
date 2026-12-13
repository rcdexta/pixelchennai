// Isometric Chennai viewer: the OpenSeadragon map plus places (pins and a carousel along the bottom), labels (place and main-road names), search,
// an English | Tamil switch, shareable view links (?lat=&lng=&zoom= or #place), focus mode (click the map to hide every widget) and the visitor pill. Data: viewer_x.json, search_x.json (lazy).
(() => {
  const $ = (s, el = document) => el.querySelector(s), $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const store = { get: k => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };
  // ---------------------------------------------------------------- language: English or Tamil, the whole interface
  // ?lang=ta or ?lang=en in the address wins, then the last choice, then the browser's own language
  const TA = {
    search: 'தேடல்', places: 'இடங்கள்', out: 'சிறிது', in: 'பெரிது', full: 'முழுத்திரை', layer: 'AI ஓவியம்', share: 'பகிர்', more: 'மேலும்', report: 'புகார்', done: 'முடிந்தது', about: 'பற்றி',
    labels: 'பெயர்கள்', tipLabels: 'இடங்கள், முக்கியச் சாலைகளின் பெயர்களை வரைபடத்தில் காட்டு (N)', kLabels: 'இடம், சாலைப் பெயர்களைக் காட்ட / மறைக்க',
    memories: 'நினைவுகள்', tipMemories: 'மக்கள் வரைபடத்தில் பதித்த நினைவுகள்; உங்கள் நினைவைப் பதிக்க ஓர் இடத்தைத் தொடவும்',
    metro: 'மெட்ரோ', tipMetro: 'மெட்ரோ: வழித்தடங்கள், நிலையங்கள், ரயில் பயணம் (M)',
    transport: 'போக்குவரத்து', tipTransport: 'மெட்ரோ, பேருந்துகள், விமானங்கள்',
    bus: 'பேருந்துகள்', tipBus: 'பேருந்துகள்: MTC வழித்தடங்களும் கால அட்டவணைப்படி ஓடும் பேருந்துகளும் (B)',
    flights: 'விமானங்கள்', tipFlights: 'விமானங்கள்: சென்னை விமான நிலையத்தின் விமானங்கள் நேரலையாக, மூன்று நிமிடம் பின்னால் (T)',
    lang: 'மொழி', langTip: 'மொழி: தமிழ். ஆங்கிலத்துக்கு மாற', hideTools: 'கருவிகளை மறை', showTools: 'கருவிகளைக் காட்டு',
    tipSearch: 'தேடல் (/)', tipPlaces: 'இந்த வரைபடத்தின் இடங்கள் (P)', tipFull: 'முழுத்திரை (F)', tipAbout: 'இந்த வரைபடம் பற்றி', tipIn: 'பெரிதாக்கு', tipOut: 'சிறிதாக்கு',
    tipShare: 'இந்தக் காட்சியின் இணைப்பைப் பகிர்', tipAi: 'AI பிக்சல் ஓவியம் காட்டப்படுகிறது. அடிப்படை வரைபடத்துக்கு மாற (L)', tipPlain: 'அடிப்படை வரைபடம் காட்டப்படுகிறது. AI பிக்சல் ஓவியத்துக்கு மாற (L)',
    close: 'மூடு', earlier: 'முந்தைய இடங்கள்', later: 'அடுத்த இடங்கள்', placesNav: 'இந்த வரைபடத்தின் இடங்கள்',
    copied: 'இணைப்பு நகலெடுக்கப்பட்டது', copyFailed: 'நகலெடுக்க முடியவில்லை. முகவரிப் பட்டியை அழுத்திப் பிடித்து நகலெடுக்கவும்.',
    focusHint: 'வரைபடம் மட்டும். கருவிகளைத் திரும்பப் பெற மீண்டும் தொடவும்.',
    searchPh: 'இடம், தெரு, அட்ச-தீர்க்கம்', searchLabel: 'வரைபடத்தில் தேடு', goCoords: 'இந்த இடத்துக்குச் செல்', outside: 'இந்த வரைபடத்துக்கு வெளியே',
    covers: 'இது 12.59 முதல் 13.29° வ, 80.13 முதல் 80.37° கி வரை உள்ளடக்கும்', noMatch: 'பொருத்தம் இல்லை. ஓர் இடம், தெரு அல்லது 13.0500, 80.2824 போன்ற அட்ச தீர்க்க ரேகையை முயலவும்.',
    Neighbourhood: 'பகுதி', Village: 'கிராமம்', Town: 'நகரம்', Area: 'பகுதி', Street: 'தெரு',
    hereNow: 'இப்போது இங்கே', visitor: 'பார்வையாளர்', visitors: 'பார்வையாளர்கள்', presenceTip: 'கடந்த ஒரு நிமிடத்தில் வரைபடத்தில் இருந்தவர்கள், இதுவரை வந்த அனைவரும்',
    credit: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> பங்களிப்பாளர்கள், Overture Maps',
    mapLabel: 'பெருநகர சென்னை வரைபடம். நகர்த்த இழுக்கவும், பெரிதாக்க உருட்டவும் அல்லது கிள்ளவும்.', miniLabel: 'பெருநகர சென்னையில் நீங்கள் இருக்கும் இடம், வடக்கு மேலே', logoLabel: 'Pixel Chennai, முழு வரைபடம்',
    aboutH: 'இந்த வரைபடம் பற்றி',
    aboutIntro: 'பெருநகர சென்னை முழுவதும் ஒரே பிக்சல் ஓவிய வரைபடமாக. வடக்கே எண்ணூர் துறைமுகம் முதல் தெற்கே மாமல்லபுரம் வரை சுமார் 60 கி.மீ. கடற்கரையை நெருங்கிப் பெரிதாக்கிப் பார்க்கலாம்.',
    builtBy: 'உருவாக்கியவர்:', madeH: 'எப்படி உருவானது',
    made1: 'ஒவ்வொரு கட்டடமும் சாலையும் ஏரியும் மரமும் திறந்த தரவிலிருந்து தொடங்குகிறது: OpenStreetMap, Overture கட்டட அடித்தடங்கள், Google Open Buildings உயரங்கள், மரங்களின் பரப்பைக் காட்டும் செயற்கைக்கோள் வரைபடம். ஒரு நிரல் அந்தத் தரவை எளிய ஐசோமெட்ரிக் வரைபடமாக வரைகிறது. ஒவ்வொரு காட்சியும் ஒரே ஐசோமெட்ரிக் வரைவு; வரைபடமும் AI ஓவியமும் ஒரே கேமராவைப் பகிர்வதால் இரண்டும் சரியாகப் பொருந்துகின்றன.',
    made2: 'ஓவியத்தை வரைவது உள்ளூரில் இயங்கும் பட மாதிரியான Qwen-Image-Edit-2511. அது ஒரு MacBook-இன் GPU-வில், வேகத்துக்கான 4-படி LoRA-வுடனும், அதே Mac-இல் பயிற்றுவித்த எங்கள் சொந்த பாணி LoRA-வுடனும் இயங்குகிறது. அந்தப் பாணி திறந்த தரவிலிருந்து, Google-இன் Nano Banana வரைந்த சில ஓடுகளைக் கொண்டு பயிற்றுவிக்கப்பட்டது; அதன் பிறகு எல்லாம் முழுக்க உள்ளூரிலேயே இயங்குகிறது.',
    made3: 'மாதிரி ஒவ்வொரு வரைவின் அமைப்பையும் அப்படியே வைத்திருக்கிறது. ஆனாலும் மொட்டைமாடிப் பொருட்கள், மக்கள், போக்குவரத்து, கடைப் பலகைகள் போன்ற சிறு விவரங்களைத் தானே கற்பனை செய்கிறது. அதனால் ஒவ்வொரு படமும் சரிபார்க்கப்பட்டு, AI ஓவியம் என்று குறிக்கப்படுகிறது. கடல், ஆறுகள், உப்பங்கழிகள் ஆகியவை வரையப்பட்ட ஒரே நீர்ப்பரப்பு; தரவைப் பின்பற்றி வரையப்பட்டவை அல்ல. அடியில் உள்ள எளிய வரைபடத்தைப் பார்க்க, கருவிகளில் <b>AI ஓவியம்</b> என்பதை அணைக்கவும்.',
    aroundH: 'பயன்படுத்தும் முறை', kDrag: 'இழு, உருட்டு அல்லது கிள்ளு', kMove: 'நகர்த்த, பெரிதாக்க', kSearch: 'இடங்கள், தெருக்கள் அல்லது அட்ச தீர்க்க ரேகையைத் தேட', kPlaces: 'இந்த வரைபடத்தின் இடங்கள்',
    kLayer: 'AI ஓவியத்தை இயக்க / அணைக்க', kFull: 'முழுத்திரை', kClose: 'மூட',
    creditsH: 'தரவும் நன்றியும்', cData: 'வரைபடத் தரவு ©', cContrib: 'பங்களிப்பாளர்கள் (ODbL)', cFoot: 'கட்டட அடித்தடங்கள்:', cHeights: 'கட்டட உயரங்கள்: Google Open Buildings 2.5D (CC BY 4.0)',
    cCanopy: 'மரங்களின் பரப்பு: Meta, World Resources Institute (CC BY 4.0); கடற்கரைகள்: ESA WorldCover (CC BY 4.0)', cType: 'எழுத்துருக்கள்: Baloo Thambi 2, Mukta Malar, Hind Madurai, Silkscreen (SIL Open Font License)', cViewer: 'காட்சிக் கருவி:',
    cFlights: 'விமானங்கள்: <a href="https://adsb.fi" target="_blank" rel="noopener">adsb.fi</a> பெறுநர்கள்; பயண வழிகள்: adsbdb.com; வானிலை: விமான நிலைய METAR, aviationweather.gov',
    repTip: 'வரைபடத்தில் உள்ள பிழையைக் குறிக்க (R)', repHint: 'தவறாகத் தெரியும் இடத்தைத் தொடவும் · R மாற்றும் · Esc நிறுத்தும்', repAsk: 'இங்கே என்ன தவறு?', repNote: 'விருப்பக் குறிப்பு, எ.கா. ஓடுகளுக்கு இடையே கூர்மையான விளிம்பு',
    cancel: 'ரத்து', save: 'சேமி', repFail: 'அந்தப் புகாரைச் சேமிக்க முடியவில்லை.', repThanks: 'நன்றி, பதிவு செய்யப்பட்டது. வேறு இடத்தைத் தொடவும், அல்லது முடிக்க Esc அழுத்தவும்.',
    Seam: 'இணைப்புக் கோடு', Sea: 'கடல்', 'Wrong place': 'தவறான இடம்', 'Looks off': 'சரியாக இல்லை', Other: 'வேறு',
  };
  const EN = {
    search: 'Search', places: 'Places', out: 'Out', in: 'In', full: 'Full', layer: 'AI art', share: 'Share', more: 'More', report: 'Report', done: 'Done', about: 'About',
    labels: 'Labels', tipLabels: 'Names of places and main roads on the map (N)', kLabels: 'Place and road names on or off',
    memories: 'Memories', tipMemories: 'Memories people pinned to the map; click a spot to pin your own',
    metro: 'Metro', tipMetro: 'Metro: the lines, their stations, and a ride on a train (M)',
    transport: 'Transport', tipTransport: 'Metro, buses and flights',
    bus: 'Buses', tipBus: 'Buses: MTC routes, and buses as the timetable runs them (B)',
    flights: 'Flights', tipFlights: 'Flights: planes at Chennai airport, live, three minutes behind (T)',
    lang: 'Language', langTip: 'Language: English. Switch to Tamil', hideTools: 'Hide tools', showTools: 'Show tools',
    tipSearch: 'Search (/)', tipPlaces: 'Places on this map (P)', tipFull: 'Full screen (F)', tipAbout: 'About this map', tipIn: 'Zoom in', tipOut: 'Zoom out',
    tipShare: 'Share a link to this view', tipAi: 'Showing the AI pixel art. Switch to the procedural drawing (L)', tipPlain: 'Showing the procedural drawing. Switch to the AI pixel art (L)',
    close: 'Close', earlier: 'Earlier places', later: 'Later places', placesNav: 'Places on this map',
    copied: 'Link copied', copyFailed: 'Copy failed. Long-press the address bar to copy instead.', focusHint: 'Just the map. Click it again to bring the tools back.',
    searchPh: 'A place, a street or lat, long', searchLabel: 'Search the map', goCoords: 'Go to these coordinates', outside: 'Outside this map',
    covers: 'It covers 12.59 to 13.29° N, 80.13 to 80.37° E', noMatch: 'No matches. Try a place, a street, or coordinates like 13.0500, 80.2824.',
    Neighbourhood: 'Neighbourhood', Village: 'Village', Town: 'Town', Area: 'Area', Street: 'Street',
    hereNow: 'here now', visitor: 'visitor', visitors: 'visitors', presenceTip: 'People on the map in the last minute, and everyone who has visited',
    aboutH: 'About this map',
    aboutIntro: 'Greater Chennai as one pixel-art map you can zoom right into, about 60 km of coast from Ennore Port in the north to Mahabalipuram in the south.',
    builtBy: 'Built by', madeH: "How it's made",
    made1: 'Every building, road, lake and tree starts from open data: OpenStreetMap and Overture building footprints, Google Open Buildings heights and a satellite map of tree canopy. A program draws that data as a plain isometric map. Every view is one isometric render, with the map and an AI illustration sharing a single camera so they line up.',
    made2: "The illustration comes from a local image model, Qwen-Image-Edit-2511, run on a MacBook's GPU with a 4-step LoRA for speed and our own style LoRA trained on that Mac. The style was trained from open data, using Google's Nano Banana for a few tiles; after that it runs completely locally.",
    made3: 'The model keeps the layout of each render, though it still invents small details such as rooftop clutter, people, traffic and shop signs, so every picture is checked and labelled as an AI illustration. The sea, rivers and backwaters are one painted water texture, not traced. Switch off <b>AI art</b> in the tools to see the plain drawing underneath.',
    aroundH: 'Getting around', kDrag: 'Drag, scroll or pinch', kMove: 'Move and zoom', kSearch: 'Search places, streets or lat, long', kPlaces: 'Places on this map', kLayer: 'AI art on or off', kFull: 'Full screen', kClose: 'Close',
    creditsH: 'Data and credits', cData: 'Map data ©', cContrib: 'contributors (ODbL)', cFoot: 'Building footprints:', cHeights: 'Building heights: Google Open Buildings 2.5D (CC BY 4.0)',
    cCanopy: 'Tree canopy: Meta and World Resources Institute (CC BY 4.0); beaches: ESA WorldCover (CC BY 4.0)', cType: 'Type: Baloo Thambi 2, Mukta Malar, Hind Madurai and Silkscreen (SIL Open Font License)', cViewer: 'Viewer:',
    cFlights: 'Flights: the receivers of <a href="https://adsb.fi" target="_blank" rel="noopener">adsb.fi</a>; routes: adsbdb.com; weather: the airport\'s METAR, aviationweather.gov',
    repTip: 'Flag a fault on the map (R)', repHint: 'Click any spot that looks wrong · R toggles · Esc stops', repAsk: "What's wrong here?", repNote: 'Optional note, e.g. hard edge between tiles',
    cancel: 'Cancel', save: 'Save', repFail: 'Could not save that report.', repThanks: 'Thanks, reported. Click another spot, or press Esc to finish.',
  };
  if (matchMedia('(hover: none)').matches) {   // a touch screen: one taps, and there is no Esc or R key
    EN.repHint = 'Tap any spot that looks wrong · Done stops'; EN.repThanks = 'Thanks, reported. Tap another spot, or tap Done to finish.';
    TA.repHint = TA.repHint.split(' · ')[0]; TA.repThanks = TA.repThanks.split(', அல்லது')[0] + '.';
  }
  const asked = new URLSearchParams(location.search).get('lang');
  const LANG = ['en', 'ta'].includes(asked) ? asked : store.get('ic-lang') || ((navigator.language || '').toLowerCase().startsWith('ta') ? 'ta' : 'en');
  const ta = LANG === 'ta', t = window.icT = k => (ta && TA[k]) || EN[k] || k;       // report.js speaks through it too
  document.documentElement.lang = LANG;
  if (ta) {       // the page's own static text
    $('#map').setAttribute('aria-label', TA.mapLabel); $('.mini').setAttribute('aria-label', TA.miniLabel); $('.logo').setAttribute('aria-label', TA.logoLabel);
    $('.credit').innerHTML = TA.credit; $('.strip').setAttribute('aria-label', TA.placesNav);
  }
  $('#q').placeholder = t('searchPh'); $('#q').setAttribute('aria-label', t('searchLabel'));
  const tr = t;
  const pname = p => ta ? p.ta : p.name, pother = p => ta ? p.name : p.ta;            // a place's name in this language, and in the other

  const ICONS = {
    menu: '<circle cx="5" cy="12" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="19" cy="12" r="1.4"/>',
    labels: '<path d="M12.6 2.6A2 2 0 0 0 11.2 2H4a2 2 0 0 0-2 2v7.2a2 2 0 0 0 .6 1.4l8.7 8.7a2.4 2.4 0 0 0 3.4 0l6.6-6.6a2.4 2.4 0 0 0 0-3.4z"/><path d="M7.5 7.5h.01"/>',   // drawn in one 24px grid, 1.75 stroke (shapes after Lucide, ISC licence)
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    places: '<path d="M9 6h12M9 12h12M9 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
    out: '<path d="M5 12h14"/>', in: '<path d="M5 12h14M12 5v14"/>',
    full: '<path d="M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M3 16v3a2 2 0 0 0 2 2h3M16 21h3a2 2 0 0 0 2-2v-3"/>',
    layer: '<path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m2 12.65 9.17 4.16a2 2 0 0 0 1.66 0L22 12.65M2 17.65l9.17 4.16a2 2 0 0 0 1.66 0L22 17.65"/>',
    share: '<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.6 13.5 6.8 4M15.4 6.5l-6.8 4"/>',
    report: '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><path d="M4 22v-7"/>',
    memories: '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/><path d="M12 15s-3.5-2.1-3.5-4.2a1.8 1.8 0 0 1 3.5-.6 1.8 1.8 0 0 1 3.5.6C15.5 12.9 12 15 12 15Z"/>',
    about: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/>',
    metro: '<rect x="4" y="3" width="16" height="16" rx="2"/><path d="M4 11h16M12 3v8M8 19l-2 3M18 22l-2-3M8 15h.01M16 15h.01"/>',
    transport: '<circle cx="6" cy="19" r="3"/><path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15"/><circle cx="18" cy="5" r="3"/>',
    bus: '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M3 11h18M8 4v7M16 4v7M7 17v3M17 17v3M7 14h.01M17 14h.01"/>',
    flights: '<path d="M17.8 19.2 16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9.1-1.1.5l-.3.5c-.2.5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3.4.8.5 1.3.3l.5-.2c.4-.3.6-.7.5-1.2z"/>',
    chev: '<path d="m9 18 6-6-6-6"/>', left: '<path d="m15 18-6-6 6-6"/>', x: '<path d="M18 6 6 18M6 6l12 12"/>',
    copy: '<rect x="8" y="8" width="14" height="14" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
    road: '<path d="M5 21 9 3M19 21 15 3M12 6v2M12 11v2M12 16v2"/>', poi: '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
    target: '<circle cx="12" cy="12" r="8"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4"/>',
    area: '<path d="M14.1 6.3 9.9 4.2a2 2 0 0 0-1.8 0L3.6 6.5a1 1 0 0 0-.6.9v12.2a1 1 0 0 0 1.4.9l3.7-1.9a2 2 0 0 1 1.8 0l4.2 2.1a2 2 0 0 0 1.8 0l4.5-2.3a1 1 0 0 0 .6-.9V5.4a1 1 0 0 0-1.4-.9l-3.7 1.9a2 2 0 0 1-1.8 0Z"/><path d="M15 6.6v14M9 3.4v14"/>',
  };
  const icon = n => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n]}</svg>`;

  // ---------------------------------------------------------------- map
  // which map: <script src="viewer.js" data-data data-search data-base data-ai> overrides these (x6.html previews the next render)
  window.icQuery = location.search;   // the address as opened, before the view rewrites it: flights.js reads ?light= and ?wx= from it
  const CFG = Object.assign({ data: 'viewer_x.json', search: 'search_x.json', base: 'tiles/chennai_x5.dzi', ai: 'tiles/chennai_ai_x5.dzi', bg: '#cfc9bc' }, document.currentScript.dataset);
  document.documentElement.style.background = document.body.style.background = CFG.bg;   // the page around the map
  // metro trains (metro.js): only when the page names their routes, <script data-metro="/metro_x6.json?v=N">, or the address says ?metro=1 to try them
  const METRO = CFG.metro || (new URLSearchParams(location.search).get('metro') === '1' ? '/metro_x6.json?v=1' : '');
  // MTC buses by the timetable (bus.js): the Buses tool shows when the page names their routes, <script data-bus="/bus_x6.json?v=N">
  // (web/index.html does), or the address says ?bus=1 to try them. Off on every visit (rc: off by default, turned on like the
  // trains); nothing of them loads until the tool is pressed.
  const BUS = CFG.bus || (new URLSearchParams(location.search).get('bus') === '1' ? '/bus_x6.json?v=1' : '');
  // live flights at the airport (flights.js, fed by /api/flights): the Flights tool shows when the page names the script,
  // <script data-flights="/flights.js?v=N">, or the address says ?flights=1. Off on every visit, like the buses.
  const FLIGHTS = CFG.flights || (new URLSearchParams(location.search).get('flights') === '1' ? '/flights.js?v=1' : '');
  // a layer given as {"u": its tiles' address, "w": width, "h": height} needs no descriptor file: a round trip less before the first tile
  const layerSrc = s => { try { const o = JSON.parse(s); return { Image: { xmlns: 'http://schemas.microsoft.com/deepzoom/2008', Url: o.u, Format: 'webp', Overlap: '0', TileSize: '512', Size: { Width: String(o.w), Height: String(o.h) } } }; } catch { return s; } };
  OpenSeadragon.setImageFormatsSupported({ webp: true });
  // tiles are cached for a year by name. A patch re-uploads the changed tiles under the same names and bumps data-tv, so every
  // tile's address gains ?v=N and browsers and Cloudflare fetch them again; object storage ignores the query.
  // data-patches lists the squares the map has redrawn by itself, [[x0, y0, x1, y1, n], ...] in AI-layer pixels: a tile
  // of the AI layer that touches one, at any zoom, carries that redraw's number too, so only those tiles are fetched again.
  if (CFG.tv) {
    const url = OpenSeadragon.DziTileSource.prototype.getTileUrl;
    let patches = []; try { patches = JSON.parse(CFG.patches || '[]'); } catch {}
    // data-redrawn names the places redrawn by hand in both layers, {n, cell, cells: "cx_cy ..."}, as cells of `cell` AI-layer
    // pixels: a tile of either layer that touches one carries n too, so a partial redraw is fetched again only where it changed.
    // A later redraw is one more of these in a list; a tile that touches both carries both names.
    // A coarse tile covers far more cells than a place has (the whole-map tiles: billions, most beyond the map's edge), so it
    // looks through the place's own cells instead; scanning every cell such a tile covers took seconds on each page load (1 Dec 2026).
    let redrawn = []; try { redrawn = [].concat(JSON.parse(CFG.redrawn || '[]') || []).map(r => { const k = r.cells.split(' '); return { n: r.n, cell: r.cell, cells: new Set(k), xy: k.map(s => s.split('_').map(Number)) }; }); } catch {}
    OpenSeadragon.DziTileSource.prototype.getTileUrl = function (level, x, y) {
      let ver = CFG.tv;
      const ai = this.tilesUrl.includes('_ai_');
      const side = this.getTileWidth(level) * 2 ** (this.maxLevel - level) * (ai ? 1 : 2), x0 = x * side, y0 = y * side;   // AI-layer pixels: the plain layer is half the size
      if (patches.length && ai) {
        let n = 0;
        for (const p of patches) if (p[0] < x0 + side && p[2] > x0 && p[1] < y0 + side && p[3] > y0) n = Math.max(n, p[4]);
        if (n) ver += '-' + n;
      }
      for (const r of redrawn) {
        const c = r.cell, ax = Math.floor(x0 / c), bx = Math.ceil((x0 + side) / c) - 1, ay = Math.floor(y0 / c), by = Math.ceil((y0 + side) / c) - 1;   // the cells the tile covers
        let hit = false;
        if ((bx - ax + 1) * (by - ay + 1) <= r.xy.length) { touch: for (let cx = ax; cx <= bx; cx++) for (let cy = ay; cy <= by; cy++) if (r.cells.has(cx + '_' + cy)) { hit = true; break touch; } }
        else hit = r.xy.some(([cx, cy]) => cx >= ax && cx <= bx && cy >= ay && cy <= by);
        if (hit) ver += '-' + r.n;
      }
      return url.call(this, level, x, y) + '?v=' + ver;
    };
  }
  const v = window.viewer = OpenSeadragon({
    id: 'map', prefixUrl: 'https://cdnjs.cloudflare.com/ajax/libs/openseadragon/4.1.0/images/', tileSources: layerSrc(CFG.base),
    showNavigationControl: false, showNavigator: false,
    imageSmoothingEnabled: false, maxZoomPixelRatio: 6, minZoomImageRatio: 0.6, visibilityRatio: 0.5, animationTime: 0.9, springStiffness: 7,
    gestureSettingsMouse: { clickToZoom: false }, gestureSettingsTouch: { pinchRotate: false }, backgroundColor: CFG.bg,
  });
  const base = () => v.world.getItemAt(0), aiItem = () => v.world.getItemCount() > 1 ? v.world.getItemAt(1) : null;
  let D = null, current = null, dockMode = null, aiOn = true, opened = false;
  const dock = $('.dock'), strip = $('.strip'), input = $('#q'), results = $('#results');
  const mobile = () => innerWidth <= 720;
  const byN = n => D.places.find(p => p.n === n);

  const poly = (c, t) => c.reduce((s, k, i) => s + k * t[i], 0);
  const ll2px = (lon, lat) => { const g = D.geo, u = lon - g.c0[0], w = lat - g.c0[1], t = [1, u, w, u * u, u * w, w * w]; return [poly(g.fx, t), poly(g.fy, t)]; };
  const px2ll = (x, y) => { const g = D.geo, u = (x - g.p0[0]) / 1e5, w = (y - g.p0[1]) / 1e5, t = [1, u, w, u * u, u * w, w * w]; return [poly(g.glo, t), poly(g.gla, t)]; };

  function centre() {
    const it = base(), c = it.viewportToImageCoordinates(v.viewport.getCenter(true));
    return [c.x, c.y, it.viewportToImageZoom(v.viewport.getZoom(true))];
  }
  // a phone's screen shows far less of the map at the same zoom, so where the map chooses the zoom itself (a place, a search
  // result, the landing) a phone gets two thirds of it. A zoom a link carries is kept as it is.
  const fit = z => mobile() ? z * 2 / 3 : z;
  function flyTo(x, y, z, instant) {    // keep the spot clear of the dock (left on desktop, bottom sheet on phones) and of the places carousel
    const it = base(), Z = it.imageToViewportZoom(z), W = v.container.clientWidth, pt = it.imageToViewportCoordinates(x, y);
    const dw = !mobile() && !dock.hidden ? 352 : 0, sh = mobile() && !dock.hidden ? dock.offsetHeight : !strip.hidden ? strip.offsetHeight + 16 : 0;
    const c = new OpenSeadragon.Point(pt.x - dw / 2 / (Z * W), pt.y + sh / 2 / (Z * W));
    stopFly(); if (window.icMetro) window.icMetro.leave();                // a flight to somewhere else ends a metro ride
    if (!instant && !calm.matches) return glide(c, 1 / Z);
    v.viewport.zoomTo(Z, null, instant);
    v.viewport.panTo(c, instant);
  }
  // a gentle flight: rise out, glide over, settle back in. van Wijk and Nuij's smooth zoom and pan, the curve d3 and Mapbox use.
  // a view is its centre plus its width w = 1 / zoom; R sets how high it rises (1.42: the far place just reaches the edge at the top)
  let flight = 0;
  const calm = matchMedia('(prefers-reduced-motion: reduce)'), stopFly = () => { cancelAnimationFrame(flight); flight = 0; };
  function glide(c1, w1) {
    const c0 = v.viewport.getCenter(true), w0 = 1 / v.viewport.getZoom(true), R = 1.42, R2 = R * R;
    const dx = c1.x - c0.x, dy = c1.y - c0.y, d = Math.hypot(dx, dy);
    let S, at;
    if (d * R2 < 1e-6 * w0) { S = Math.log(w1 / w0) / R; at = t => [t, w0 * Math.exp(R * t * S)]; }     // same spot: zoom only
    else {
      const r = (w, k) => { const b = (w1 * w1 - w0 * w0 + k * R2 * R2 * d * d) / (2 * w * R2 * d); return Math.log(Math.sqrt(b * b + 1) - b); };
      const r0 = r(w0, 1), r1 = r(w1, -1), ch = Math.cosh(r0), sh = Math.sinh(r0);
      S = (r1 - r0) / R;
      at = t => { const q = R * t * S + r0; return [w0 / (R2 * d) * (ch * Math.tanh(q) - sh), w0 * ch / Math.cosh(q)]; };
    }
    const ms = Math.max(1200, Math.min(4200, Math.abs(S) * 820)), t0 = performance.now();
    const ease = t => 0.5 - Math.cos(Math.PI * t) / 2;                    // soft start, soft landing
    const step = now => {
      const t = Math.min(1, (now - t0) / ms), [u, w] = t < 1 ? at(ease(t)) : [1, w1];
      v.viewport.zoomTo(1 / w, null, true);
      v.viewport.panTo(new OpenSeadragon.Point(c0.x + u * dx, c0.y + u * dy), true);
      flight = t < 1 ? requestAnimationFrame(step) : 0;
    };
    flight = requestAnimationFrame(step);
  }
  for (const ev of ['canvas-press', 'canvas-scroll', 'canvas-pinch', 'canvas-key']) v.addHandler(ev, stopFly);   // the visitor takes the wheel
  const viewQuery = () => { const [x, y, z] = centre(), [lon, lat] = px2ll(x, y); return `?lat=${lat.toFixed(5)}&lng=${lon.toFixed(5)}&zoom=${z.toFixed(2)}`; };
  const shareUrl = () => location.origin + location.pathname + (current ? '#' + current.slug : viewQuery());
  let urlT = 0;
  function writeUrl() {
    clearTimeout(urlT);
    urlT = setTimeout(() => { if (D && opened) history.replaceState(null, '', current ? location.pathname + '#' + current.slug : viewQuery()); }, 500);
  }
  v.addHandler('animation-finish', writeUrl);
  // Pixel art shrunk by an odd factor with nearest-neighbour turns into speckle: smooth only while the art is shrunk,
  // and keep pixels hard-edged once each one covers a device pixel or more. Zooms that land (0.5, 1) are exact pyramid levels.
  let smoothing = null;
  function smooth() {                // also when the AI layer arrives or the layer changes: its pixels are half the size
    const it = aiOn && aiItem() ? aiItem() : base(); if (!it) return;
    const want = it.viewportToImageZoom(v.viewport.getZoom(true)) * devicePixelRatio < 0.99;
    if (want !== smoothing) { smoothing = want; v.drawer.setImageSmoothingEnabled(want); }
  }
  v.addHandler('zoom', smooth);
  const PRI = { heritage: 0, coast: 1, landmarks: 1, areas: 2 };
  let declT = 0;
  const FEATURED = ['marina-beach', 'lighthouse', 'kapaleeshwarar-temple', 'mylapore', 'parthasarathy-temple', 'chennai-central', 'elliot-s-beach', 'shore-temple'];
  function declutter() {            // greedy: keep the current place, then landmarks before neighbourhoods; hide any pin that would overlap
    if (!D || !D.places[0].pin) return;
    const kept = [], order = [...D.places].sort((a, b) => (b === current) - (a === current) || PRI[a.cat] - PRI[b.cat] || a.n - b.n);
    for (const p of order) {
      const r = p.pin.getBoundingClientRect(), box = [r.left - 4, r.top - 4, r.right + 4, r.bottom + 4];
      const hit = p !== current && kept.some(k => box[0] < k[2] && box[2] > k[0] && box[1] < k[3] && box[3] > k[1]);
      p.pin.classList.toggle('hide', hit); if (!hit) kept.push(box);
    }
    drawRoads(kept);
  }
  // labels mode: every place's name beside its number, and the main roads named along their course.
  // D.roads holds [name, Tamil, x, y, degrees, rank, tier]. Only the names in view are drawn, coarser tiers from further
  // out, and a name gives way to a pin or to a bigger road's name it would overlap.
  let labelsOn = store.get('ic-labels') !== 'off';
  const roadLayer = document.createElement('div'); roadLayer.className = 'roads'; $('#map').appendChild(roadLayer);
  const roadEls = new Map(), TIER_ZOOM = [0.045, 0.11, 0.26];
  function drawRoads(kept) {
    const show = new Map();
    if (labelsOn && D && D.roads && opened) {
      const z = centre()[2], it = base(), W = innerWidth, H = innerHeight;
      D.roads.forEach((r, i) => {
        if (z < TIER_ZOOM[r[6]]) return;
        const p = v.viewport.pixelFromPoint(it.imageToViewportCoordinates(r[2], r[3]), true);
        if (p.x < -60 || p.x > W + 60 || p.y < -30 || p.y > H + 30) return;
        const text = ta ? r[1] : r[0], w = text.length * (ta ? 7.4 : 8.2) + 16, h = 20, c = Math.abs(Math.cos(r[4] * Math.PI / 180)), sn = Math.abs(Math.sin(r[4] * Math.PI / 180));
        const bw = (w * c + h * sn) / 2 + 8, bh = (w * sn + h * c) / 2 + 6, box = [p.x - bw, p.y - bh, p.x + bw, p.y + bh];
        if (kept.some(k => box[0] < k[2] && box[2] > k[0] && box[1] < k[3] && box[3] > k[1])) return;
        kept.push(box); show.set(i, [p, r, text]);
      });
    }
    for (const [i, el] of roadEls) if (!show.has(i)) { el.remove(); roadEls.delete(i); }
    for (const [i, [p, r, text]] of show) {
      let el = roadEls.get(i);
      if (!el) { el = document.createElement('span'); el.className = 'road'; if (ta) el.lang = 'ta'; el.textContent = text; roadLayer.appendChild(el); roadEls.set(i, el); }
      el.style.transform = `translate(${p.x.toFixed(1)}px, ${p.y.toFixed(1)}px) translate(-50%, -50%) rotate(${r[4]}deg)`;
    }
  }
  function setLabels(on) {
    labelsOn = on; store.set('ic-labels', on ? 'on' : 'off'); document.body.classList.toggle('labels', on);
    tool('labels').setAttribute('aria-pressed', on); declutter();
  }
  v.addHandler('update-viewport', () => { cancelAnimationFrame(declT); declT = requestAnimationFrame(declutter); });

  function setLayer(on) {
    aiOn = on; const it = aiItem(); if (it) it.setOpacity(on ? 1 : 0); smooth();
    const b = tool('layer'); b.setAttribute('aria-pressed', on);
    b.title = t(on ? 'tipAi' : 'tipPlain'); underlay();
  }
  // The plain drawing is not fetched where the art hides it, which halves the tiles a visit downloads. data-cover names a
  // small file of where the art is solid (one cell per 512 art pixels, drawn two cells inside its true edge): a view lying
  // wholly on solid cells shows no drawing beneath, so that layer is switched off there and OpenSeadragon asks for none of
  // its tiles. The drawing comes back at the art's edge, zoomed out, with the art switched off, and for good if the file
  // doesn't arrive or an art tile that should exist fails to load.
  let cover = null, coverOff = !CFG.cover, aiComing = false;
  function underlay() {
    const b = base(); if (!b) return;
    let hide = false;
    if (!coverOff && aiOn && (aiItem() || aiComing)) {
      if (!cover) return;                                                  // still on its way: leave the layer as it is
      const r = v.viewport.getBounds(true), k = cover.k;
      const x0 = Math.floor(r.x * k), y0 = Math.floor(r.y * k), x1 = Math.ceil((r.x + r.width) * k), y1 = Math.ceil((r.y + r.height) * k);
      hide = x0 >= 0 && y0 >= 0 && x1 <= cover.w && y1 <= cover.h && cover.sum(x0, y0, x1, y1) === (x1 - x0) * (y1 - y0);
    }
    if (b.getOpacity() !== (hide ? 0 : 1)) b.setOpacity(hide ? 0 : 1);
  }
  const drawingBack = () => { if (!coverOff) { coverOff = true; underlay(); } };
  if (CFG.cover) {
    fetch(CFG.cover).then(r => r.json()).then(d => {
      const w = d.w, h = d.h, S = new Uint32Array((w + 1) * (h + 1));      // solid cells above and left of each point
      for (let y = 0; y < h; y++) {
        const on = new Uint8Array(w), row = d.rows[y]; for (let i = 0; i < row.length; i += 2) on.fill(1, row[i], row[i + 1]);
        for (let x = 0, n = 0; x < w; x++) { n += on[x]; S[(y + 1) * (w + 1) + x + 1] = S[y * (w + 1) + x + 1] + n; }
      }
      cover = { w, h, k: d.aw / d.px, sum: (x0, y0, x1, y1) => S[y1 * (w + 1) + x1] - S[y0 * (w + 1) + x1] - S[y1 * (w + 1) + x0] + S[y0 * (w + 1) + x0] };
      underlay();
    }).catch(drawingBack);
    setTimeout(() => { if (!cover) drawingBack(); }, 5000);
    v.addHandler('update-viewport', underlay);
    v.addHandler('tile-load-failed', e => {                                // an art tile that touches solid cells must exist
      if (!cover || coverOff || !e.tile || e.tiledImage !== aiItem()) return;
      const q = e.tile.bounds, k = cover.k, x0 = Math.max(0, Math.floor(q.x * k)), y0 = Math.max(0, Math.floor(q.y * k));
      const x1 = Math.min(cover.w, Math.ceil((q.x + q.width) * k)), y1 = Math.min(cover.h, Math.ceil((q.y + q.height) * k));
      if (x1 > x0 && y1 > y0 && cover.sum(x0, y0, x1, y1) > 0) drawingBack();
    });
  }
  v.addOnceHandler('open', () => {
    opened = true;
    if (!coverOff && aiOn) { aiComing = true; base().setOpacity(0); }      // decided once the cover file is in (underlay)
    const ai = layerSrc(CFG.ai), addAi = () => v.addTiledImage({ tileSource: ai, x: 0, width: 1, success: () => { setLayer(aiOn); metroWhenIdle(); }, error: () => { aiComing = false; drawingBack(); } });
    if (typeof ai !== 'string') addAi();                                   // described in the page: nothing to ask the server
    else fetch(ai, { method: 'HEAD' }).then(r => { if (r.ok) addAi(); else { tool('layer').hidden = true; aiComing = false; drawingBack(); } }).catch(() => { tool('layer').hidden = true; aiComing = false; drawingBack(); });
    ready(); if (FLIGHTS) flights().catch(() => { flightsJs = null; });   // Chennai's light, weather and clock with the first picture (flights.js, its planes off till the tool is pressed; rc, 12 Dec 2026)
  });

  // ---------------------------------------------------------------- tools
  const RIDES = [...(METRO ? [['metro', t('metro')]] : []), ...(BUS ? [['bus', t('bus')]] : []), ...(FLIGHTS ? [['flights', t('flights')]] : [])];   // on a phone, in a menu Transport opens (rc, 12 Dec 2026)
  const TOOLS = [['search', t('search')], ['places', t('places')], 0, ['full', t('full')], 0,
    ['layer', t('layer')], ['labels', t('labels')], ['memories', t('memories')], ...(RIDES.length ? [['transport', t('transport')], 3, ...RIDES, 2] : []), ['menu', t('more')], 1, ['share', t('share')], ['report', t('report')], ['about', t('about')], ['lang', t('lang')], 2, 0, ['collapse', '']];
  const nav = $('.tools');
  nav.innerHTML = TOOLS.map(t => !t ? '<i class="sep" aria-hidden="true"></i>' : t === 1 ? '<div class="tools-menu">' : t === 3 ? '<div class="tools-sub">' : t === 2 ? '</div>' :
    `<button class="tool${t[0] === 'search' ? ' tool-search' : ''}" type="button" data-tool="${t[0]}"${t[0] === 'report' ? ' hidden' : ''}
      aria-label="${t[1] || EN.hideTools}">${t[0] === 'lang' ? `<span class="sw" aria-hidden="true"><b${ta ? '' : ' class="on"'}>EN</b><b lang="ta"${ta ? ' class="on"' : ''}>த</b></span>`
        : icon(t[0] === 'collapse' ? 'chev' : t[0])}${t[1] ? `<span class="lbl">${t[1]}</span>` : ''}</button>`).join('');
  const tool = n => nav.querySelector(`[data-tool="${n}"]`);
  tool('full').hidden = !document.documentElement.requestFullscreen;
  tool('search').title = t('tipSearch'); tool('places').title = t('tipPlaces'); tool('full').title = t('tipFull'); tool('about').title = t('tipAbout');
  tool('share').title = t('tipShare');
  tool('labels').title = t('tipLabels'); tool('memories').title = t('tipMemories'); tool('memories').setAttribute('aria-pressed', false);
  if (METRO) { tool('metro').title = t('tipMetro'); tool('metro').setAttribute('aria-pressed', false); nav.classList.add('more'); }
  if (BUS) { tool('bus').title = t('tipBus'); tool('bus').setAttribute('aria-pressed', false); }
  if (FLIGHTS) { tool('flights').title = t('tipFlights'); tool('flights').setAttribute('aria-pressed', false); }
  if (RIDES.length) tool('transport').title = t('tipTransport');
  tool('lang').title = t('langTip'); tool('lang').setAttribute('aria-label', t('langTip')); tool('collapse').setAttribute('aria-label', t('hideTools'));
  if (store.get('ic-tools') === 'collapsed') nav.classList.add('collapsed'), tool('collapse').setAttribute('aria-label', t('showTools'));
  const menu = on => { nav.classList.toggle('menu-open', on); tool('menu').setAttribute('aria-expanded', on); };
  const rides = on => {                     // the Transport menu, over its button
    const b = tool('transport'); if (!b) return;
    nav.classList.toggle('sub-open', on); b.setAttribute('aria-expanded', on);
    if (on) $('.tools-sub', nav).style.right = Math.max(6, nav.clientWidth - b.offsetLeft - b.offsetWidth) + 'px';
  };
  menu(false); rides(false);
  addEventListener('pointerdown', e => { if (!nav.contains(e.target)) { menu(false); rides(false); } }, true);
  nav.addEventListener('click', e => {
    const b = e.target.closest('[data-tool]'); if (!b) return;
    const t = b.dataset.tool;
    menu(t === 'menu' && !nav.classList.contains('menu-open'));   // any other tool, one of the menu's own too, closes it
    rides(t === 'transport' && !nav.classList.contains('sub-open'));   // and so the Transport menu
    if (t === 'search') openSearch();
    if (t === 'places') strip.hidden ? showPlaces() : closePlaces();
    if (t === 'full') document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen().catch(() => {});
    if (t === 'layer') setLayer(!aiOn);
    if (t === 'labels') setLabels(!labelsOn);
    if (t === 'memories') setMemories(!memOn);
    if (t === 'metro') metro().then(m => m.toggle()).catch(() => { metroJs = null; });
    if (t === 'bus') bus().then(m => m.toggle()).catch(() => { busJs = null; });
    if (t === 'flights') flights().then(m => { const on = m.toggle(); b.setAttribute('aria-pressed', on); if (on && mobile() && !strip.hidden) closePlaces(); }).catch(() => { flightsJs = null; });   // on a phone the carousel makes way, as the metro's and the buses' panels do
    if (t === 'share') share();
    if (t === 'about') dockMode === 'about' ? closeDock() : showAbout();
    if (t === 'collapse') { const c = nav.classList.toggle('collapsed'); store.set('ic-tools', c ? 'collapsed' : ''); b.setAttribute('aria-label', tr(c ? 'showTools' : 'hideTools')); }
    if (t === 'lang') switchLang();
  });
  function switchLang() {       // the page is rebuilt in the other language, on the same view, with the same panel open
    store.set('ic-lang', ta ? 'en' : 'ta');
    try { sessionStorage.setItem('ic-reopen', dockMode === 'about' ? 'about' : !strip.hidden && !current ? 'places' : ''); } catch {}
    const q = new URLSearchParams(current ? '' : viewQuery().slice(1)); q.delete('lang');
    location.replace(location.pathname + (q.toString() ? '?' + q : '') + (current ? '#' + current.slug : ''));
    if (current) location.reload();       // only the fragment changed: the page would not load again by itself
  }
  // memories: off on a first visit, remembered per browser. memories.js and /api/memories load only once it is turned on.
  let memOn = store.get('ic-memories') === 'on', memJs = null;
  function setMemories(on) {
    memOn = on; store.set('ic-memories', on ? 'on' : 'off'); tool('memories').setAttribute('aria-pressed', on);
    if (on && !memJs) memJs = new Promise((ok, no) => document.head.appendChild(Object.assign(document.createElement('script'), { src: '/memories.js?v=2', onload: ok, onerror: no })));
    if (memJs) memJs.then(() => window.icMemories(memOn)).catch(() => { memJs = null; });
  }
  // metro trains: metro.js and the routes load only on a page that asks for them (METRO), when the Metro tool is pressed
  // MTC buses: bus.js and its data load when the Buses tool is pressed, and never before
  let busJs = null;
  const bus = () => busJs || (busJs = new Promise((ok, no) => { document.head.appendChild(Object.assign(document.createElement('script'), { src: '/bus.js?v=2', onload: () => ok(window.icBus), onerror: no })).dataset.src = BUS; }));
  let flightsJs = null;
  const flights = () => flightsJs || (flightsJs = new Promise((ok, no) => { document.head.appendChild(Object.assign(document.createElement('script'), { src: FLIGHTS, onload: () => ok(window.icFlights), onerror: no })); }));
  let metroJs = null;
  const metro = () => metroJs || (metroJs = new Promise((ok, no) => { document.head.appendChild(Object.assign(document.createElement('script'), { src: '/metro.js?v=1', onload: () => ok(window.icMetro), onerror: no })).dataset.src = METRO; }));
  function metroWhenIdle() {
    if (!METRO) return;
    try { if (sessionStorage.getItem('ic-metro')) return void metro().catch(() => { metroJs = null; }); } catch {}   // the page was left in the middle of a ride or with the lines showing: metro.js takes that up again, at once
    // otherwise nothing: the metro's script and routes load when the Metro tool is pressed (rc, 29 Nov 2026: "all bus or train
    // related data should be lazy loaded when the buttons are clicked")
  }
  function syncTools() {
    tool('places').setAttribute('aria-pressed', !strip.hidden);
    tool('about').setAttribute('aria-pressed', dockMode === 'about');
  }

  // ---------------------------------------------------------------- locator: Greater Chennai laid flat, north up, with the current view as its ground footprint
  function miniMap() {
    const M = D.mini, box = $('.mini'); if (!M || !box) return;
    const [a, b, c, d, e, f] = M.A, det = a * e - b * d, img = $('img', box), poly = $('polygon', box), dot = $('circle', box);
    img.src = M.img; box.style.aspectRatio = `${M.w} / ${M.h}`; $('svg', box).setAttribute('viewBox', `0 0 ${M.w} ${M.h}`); box.hidden = false;
    const toMini = (x, y) => { const E = (e * (x - c) - b * (y - f)) / det, N = (a * (y - f) - d * (x - c)) / det;     // map px -> UTM -> locator px
      return [(E - M.e[0]) / (M.e[1] - M.e[0]) * M.w, (M.n[1] - N) / (M.n[1] - M.n[0]) * M.h]; };
    const toPx = (u, w) => { const E = M.e[0] + u * (M.e[1] - M.e[0]), N = M.n[1] - w * (M.n[1] - M.n[0]); return [a * E + b * N + c, d * E + e * N + f]; };
    let t = 0;
    const draw = () => {
      const r = v.viewport.getBounds(true), it = base();
      const pts = [[r.x, r.y], [r.x + r.width, r.y], [r.x + r.width, r.y + r.height], [r.x, r.y + r.height]]
        .map(([x, y]) => { const q = it.viewportToImageCoordinates(x, y); return toMini(q.x, q.y); });
      poly.setAttribute('points', pts.map(q => q.map(n => n.toFixed(1)).join(',')).join(' '));
      const span = Math.max(...pts.map(q => Math.hypot(q[0] - pts[0][0], q[1] - pts[0][1])));
      dot.setAttribute('cx', (pts.reduce((s, q) => s + q[0], 0) / 4).toFixed(1)); dot.setAttribute('cy', (pts.reduce((s, q) => s + q[1], 0) / 4).toFixed(1));
      dot.style.visibility = span < 28 ? 'visible' : 'hidden';                  // zoomed right in, the footprint is a speck: mark it
    };
    v.addHandler('update-viewport', () => { cancelAnimationFrame(t); t = requestAnimationFrame(draw); });
    draw();
    let drag = null;                                                              // a click flies there, a drag pans live
    const at = ev => { const r = img.getBoundingClientRect(); return toPx((ev.clientX - r.left) / r.width, (ev.clientY - r.top) / r.height); };
    box.addEventListener('pointerdown', ev => { drag = { x: ev.clientX, y: ev.clientY, moved: false }; box.setPointerCapture(ev.pointerId); ev.preventDefault(); });
    box.addEventListener('pointermove', ev => {
      if (!drag || (!drag.moved && Math.hypot(ev.clientX - drag.x, ev.clientY - drag.y) < 4)) return;
      drag.moved = true; box.classList.add('dragging'); const [x, y] = at(ev); flyTo(x, y, centre()[2], true);
    });
    box.addEventListener('pointerup', ev => { if (drag && !drag.moved) { const [x, y] = at(ev); flyTo(x, y, centre()[2]); } drag = null; box.classList.remove('dragging'); });
    box.addEventListener('pointercancel', () => { drag = null; box.classList.remove('dragging'); });
  }
  function ready() {
    if (!D || !opened) return;
    for (const p of D.places) {
      const el = document.createElement('div'); el.className = 'pin'; el.title = pname(p);
      el.innerHTML = `<span class="b"><span>${p.n}</span><em class="nm"${ta ? ' lang="ta"' : ''}>${esc(pname(p))}</em></span><i></i>`;
      v.addOverlay({ element: el, location: base().imageToViewportCoordinates(p.x, p.y), placement: OpenSeadragon.Placement.BOTTOM });
      new OpenSeadragon.MouseTracker({ element: el, clickHandler: () => openPlace(p) });
      p.pin = el;
    }
    setLabels(labelsOn);
    if (memOn) setMemories(true);
    const q = new URLSearchParams(location.search), h = decodeURIComponent(location.hash.slice(1));
    const lat = parseFloat(q.get('lat')), lng = parseFloat(q.get('lng')), z = parseFloat(q.get('zoom'));
    const hit = h && (D.places.find(p => p.slug === h) || D.places.find(p => p.slug.startsWith(h)));
    if (Number.isFinite(lat) && Number.isFinite(lng)) { const [x, y] = ll2px(lng, lat); flyTo(x, y, Number.isFinite(z) ? z : 0.8, true); }
    else if (hit) openPlace(hit, true);
    else {       // no link: land on one of the places the map shows best, a different one each visit
      const pick = FEATURED.map(sl => D.places.find(p => p.slug === sl)).filter(Boolean);
      openPlace(pick[Math.floor(Math.random() * pick.length)] || D.places[0], true, 0.5);   // wide enough to see where it sits
    }

    miniMap();
    let reopen = ''; try { reopen = sessionStorage.getItem('ic-reopen') || ''; sessionStorage.removeItem('ic-reopen'); } catch {}
    if (reopen === 'about') showAbout(); else if (reopen === 'places') showPlaces();
  }
  fetch(CFG.data).then(r => r.json()).then(d => {
    D = d; D.places.forEach(p => { p.k = `${norm(p.name)} ${norm(p.ta)} ${norm(p.area)}`; });
    ready();
  });

  // ---------------------------------------------------------------- places: pins on the map, a carousel along the bottom
  function setCurrent(p) {
    if (current && current.pin) current.pin.classList.remove('on');
    current = p; if (p && p.pin) p.pin.classList.add('on');
    $$('.pc', strip).forEach(c => c.setAttribute('aria-current', p && +c.dataset.n === p.n ? 'true' : 'false'));
  }
  function showDock(mode, html) {
    const was = !dock.hidden; dockMode = mode; dock.innerHTML = html; dock.hidden = false;
    document.body.classList.add('dock-open');
    if (!was) { dock.classList.add('enter'); requestAnimationFrame(() => requestAnimationFrame(() => dock.classList.remove('enter'))); }
    $('.dock-body', dock).scrollTop = 0; syncTools();
  }
  function closeDock() {
    dock.hidden = true; dockMode = null; document.body.classList.remove('dock-open'); syncTools(); writeUrl();
  }
  const head = () => `<div class="dock-h"><h2${ta ? ' lang="ta"' : ''}>${t('aboutH')}<span lang="${ta ? 'en' : 'ta'}">${ta ? EN.aboutH : TA.aboutH}</span></h2><button class="icon-btn" type="button" data-act="close" aria-label="${t('close')}">${icon('x')}</button></div>`;

  function showPlaces() {
    if (!D) return;
    if (!dock.hidden) closeDock();
    if (!strip.firstChild) strip.innerHTML = `<button class="strip-go" type="button" data-dir="-1" aria-label="${t('earlier')}">${icon('left')}</button>
      <ol class="strip-row">${D.places.map(p => `<li><button class="pc" type="button" data-n="${p.n}">
        <img data-src="${p.img}?v=2" alt="" width="160" height="100" draggable="false">
        <span class="pc-t"><span class="num">${p.n}</span><b${ta ? ' lang="ta"' : ''}>${esc(pname(p))}</b><span lang="${ta ? 'en' : 'ta'}">${esc(pother(p))}</span></span></button></li>`).join('')}</ol>
      <button class="strip-go" type="button" data-dir="1" aria-label="${t('later')}">${icon('chev')}</button>`;
    if (!$('img[src]', strip)) {                                           // a picture is fetched as its card nears the visible part of the row
      const near = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.src = e.target.dataset.src; near.unobserve(e.target); } }), { root: $('.strip-row', strip), rootMargin: innerWidth <= 720 ? '0px 150px' : '0px 340px' });
      $$('img[data-src]', strip).forEach(i => near.observe(i));
    }
    const was = !strip.hidden; strip.hidden = false; document.body.classList.add('strip-open');
    if (!was) { strip.classList.add('enter'); requestAnimationFrame(() => requestAnimationFrame(() => strip.classList.remove('enter'))); }
    setCurrent(current); syncTools();
  }
  function closePlaces() {
    strip.hidden = true; document.body.classList.remove('strip-open'); setCurrent(null); syncTools(); writeUrl();
  }
  function openPlace(p, instant, z = 1) {
    if (!p) return;
    clearSpot(); showPlaces(); setCurrent(p);
    const card = $(`.pc[data-n="${p.n}"]`, strip), row = $('.strip-row', strip);
    if (card) row.scrollTo({ left: card.offsetLeft - (row.clientWidth - card.offsetWidth) / 2, behavior: instant || calm.matches ? 'auto' : 'smooth' });
    flyTo(p.x, p.y, fit(z), instant); writeUrl();
  }
  strip.addEventListener('click', e => {
    const go = e.target.closest('.strip-go'), row = $('.strip-row', strip);
    if (go) return row.scrollBy({ left: +go.dataset.dir * row.clientWidth * 0.8, behavior: calm.matches ? 'auto' : 'smooth' });
    const c = e.target.closest('.pc'); if (c) openPlace(byN(+c.dataset.n));
  });
  strip.addEventListener('wheel', e => {          // a mouse wheel scrolls the row sideways
    if (Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return;
    $('.strip-row', strip).scrollLeft += e.deltaY; e.preventDefault();
  }, { passive: false });
  strip.addEventListener('mouseover', e => {      // point at the pin of the place under the cursor
    const c = e.target.closest('.pc'); $$('.pin.hint').forEach(p => p.classList.remove('hint'));
    if (c) { const p = byN(+c.dataset.n); if (p && p.pin) p.pin.classList.add('hint'); }
  });
  strip.addEventListener('mouseleave', () => $$('.pin.hint').forEach(p => p.classList.remove('hint')));
  function showAbout() {
    if (!strip.hidden) closePlaces();
    showDock('about', `${head()}<div class="dock-body about">
      <a class="featured" href="https://isometriccities.com/" target="_blank" rel="noopener" title="Featured on Isometric Cities">
        <img src="https://isometriccities.com/badge.svg" alt="Featured on Isometric Cities" width="200" height="48"></a>
      <p>${t('aboutIntro')}</p>
      <p class="by">${t('builtBy')} <a href="https://x.com/rcdexta" target="_blank" rel="noopener">@rcdexta</a>${ta ? '' : '.'}<br>
        ${ta ? '<a href="https://agent.cloud" target="_blank" rel="noopener">agent.cloud</a>-இல் இயங்குகிறது' : 'Hosted on <a href="https://agent.cloud" target="_blank" rel="noopener">agent.cloud</a>.'}</p>
      <h3>${t('madeH')}</h3>
      <p>${t('made1')}</p>
      <p>${t('made2')}</p>
      <p>${t('made3')}</p>
      <h3>${t('aroundH')}</h3>
      <div class="keys"><span>${t('kDrag')}</span><span>${t('kMove')}</span><span><kbd>/</kbd></span><span>${t('kSearch')}</span>
        <span><kbd>P</kbd></span><span>${t('kPlaces')}</span><span><kbd>L</kbd></span><span>${t('kLayer')}</span><span><kbd>N</kbd></span><span>${t('kLabels')}</span><span><kbd>F</kbd></span><span>${t('kFull')}</span><span><kbd>Esc</kbd></span><span>${t('kClose')}</span></div>
      <h3>${t('creditsH')}</h3>
      <ul><li>${t('cData')} <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> ${t('cContrib')}</li>
        <li>${t('cFoot')} <a href="https://overturemaps.org">Overture Maps Foundation</a></li>
        <li>${t('cHeights')}</li>
        <li>${t('cCanopy')}</li>
        <li>${t('cType')}</li>
        ${FLIGHTS ? `<li>${t('cFlights')}</li>` : ''}
        <li>${t('cViewer')} <a href="https://openseadragon.github.io">OpenSeadragon</a></li></ul></div>`);
    writeUrl();
  }
  dock.addEventListener('click', e => { if (e.target.closest('[data-act="close"]')) closeDock(); });

  // ---------------------------------------------------------------- share
  let toastT = 0;
  function toast(msg, go) {       // with go the toast is a button that does it, and stays long enough to be read and reached (myreports.js)
    const t = $('.toast'); t.textContent = go ? '' : msg; t.classList.toggle('act', !!go); t.classList.add('show');
    if (go) t.appendChild(Object.assign(document.createElement('button'), { type: 'button', textContent: msg, onclick: () => { t.classList.remove('show'); go(); } }));
    clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove('show'), go ? 9000 : 1800);
  }
  function copy(text, msg) {
    const fallback = () => { const ta = Object.assign(document.createElement('textarea'), { value: text }); document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); toast(msg); } catch { toast(t('copyFailed')); } ta.remove(); };
    if (navigator.clipboard) navigator.clipboard.writeText(text).then(() => toast(msg), fallback); else fallback();
  }
  async function share() {
    if (!D) return;
    const url = shareUrl(), title = current ? `${pname(current)} · Pixel Chennai` : 'Pixel Chennai';
    if (navigator.share && matchMedia('(pointer: coarse)').matches) { try { await navigator.share({ title, url }); return; } catch (e) { if (e.name === 'AbortError') return; } }
    copy(url, t('copied'));
  }

  // ---------------------------------------------------------------- search
  // search core: from here to its end mark it touches no page, so tests/test_search.py runs it in node on the real data
  function norm(s) { return String(s || '').toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g, '').replace(/[^\p{L}\p{N}\p{M}]+/gu, ' ').trim(); }
  const score = (k, q) => k.startsWith(q) ? 0 : (' ' + k).includes(' ' + q) ? 1 : k.includes(q) ? 2 : -1;
  const uniq = (list, key) => { const s = new Set(); return list.filter(e => { const k = key(e); return !s.has(k) && s.add(k); }); };
  const take = (list, q, n) => list.map(e => [score(e.k, q), e]).filter(a => a[0] >= 0).sort((a, b) => a[0] - b[0]).slice(0, n).map(a => a[1]);
  // A forgiving match, for what the exact one misses: spacing and punctuation don't count ("Elliots" finds Elliot's Beach), and a
  // word may be a letter off from 4 letters, two from 8 ("Conran" finds Conron); the last word may still be half typed.
  function edits(a, b, max) {        // edits from a to b (a letter added, dropped, changed or two swapped), or max + 1 once past max
    if (Math.abs(a.length - b.length) > max) return max + 1;
    let p2 = [], p = [...Array(b.length + 1).keys()];
    for (let i = 1; i <= a.length; i++) {
      const r = [i]; let low = i;
      for (let j = 1; j <= b.length; j++) {
        r[j] = Math.min(p[j] + 1, r[j - 1] + 1, p[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
        if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) r[j] = Math.min(r[j], p2[j - 2] + 1);
        low = Math.min(low, r[j]);
      }
      if (low > max) return max + 1;
      p2 = p; p = r;
    }
    return p[b.length];
  }
  function near(e, q, qc, qw) {      // how far entry e is from the query (0 is no edit), or -1
    if (!e.w) { e.w = e.k.split(' '); e.c = e.w.join(''); }
    for (let i = 0, o = 0; i < e.w.length; o += e.w[i].length, i++) if (e.c.startsWith(qc, o)) return 0;
    let cost = 0;
    for (let j = 0; j < qw.length; j++) {
      const a = qw[j], max = a.length >= 8 ? 2 : a.length >= 4 ? 1 : 0, last = j === qw.length - 1; let best = max + 1;
      for (const w of e.w) {
        if (w.startsWith(a)) { best = 0; break; }
        if (max) best = Math.min(best, edits(a, w, max), last && w.length > a.length ? edits(a, w.slice(0, a.length), max) : best);
      }
      if (best > max) return -1;
      cost += best;
    }
    return cost;
  }
  const loose = (list, q, n, qc, qw) => list.map(e => [score(e.k, q) < 0 ? near(e, q, qc, qw) : -1, e]).filter(a => a[0] >= 0).sort((a, b) => a[0] - b[0]).slice(0, n).map(a => a[1]);
  // What a query finds, in order: the exact matches as before (places, names outside the map, neighbourhoods, streets, points of
  // interest), so a search that found something still finds it first; then up to 5 forgiving ones. Each is [kind, entry].
  function matches(q, places, ix) {
    const out = [], street = s => s[0] + s[5];
    take(places, q, 4).forEach(p => out.push(['place', p]));
    take(ix.outside || [], q, 2).forEach(o => out.push(['outside', o]));
    take(ix.areas, q, 3).forEach(a => out.push(['area', a]));
    uniq(take(ix.streets, q, 12), street).slice(0, 5).forEach(s => out.push(['street', s]));
    take(ix.pois, q, 5).forEach(p => out.push(['poi', p]));
    const qc = q.replace(/ /g, ''), qw = q.split(' ');
    if (qc.length < 4 || /^[\d ]+$/.test(q)) return out;
    const seen = new Set(out.filter(m => m[0] === 'street').map(m => street(m[1]))), more = [];
    loose(places, q, 4, qc, qw).forEach(p => more.push(['place', p]));
    loose(ix.outside || [], q, 2, qc, qw).forEach(o => more.push(['outside', o]));
    loose(ix.areas, q, 3, qc, qw).forEach(a => more.push(['area', a]));
    uniq(loose(ix.streets, q, 12, qc, qw).filter(s => !seen.has(street(s))), street).slice(0, 5).forEach(s => more.push(['street', s]));
    loose(ix.pois, q, 5, qc, qw).forEach(p => more.push(['poi', p]));
    return out.concat(more.slice(0, 5));
  }
  // A latitude and longitude, either way round ("13.05, 80.28"): [lat, lon] on the map, 'outside' off it, or null for none
  function coords(raw, b) {
    const ll = raw.match(/^(-?\d{1,3}(?:\.\d+)?)\s*[,\s]\s*(-?\d{1,3}(?:\.\d+)?)$/);
    if (!ll) return null;
    let lat = +ll[1], lon = +ll[2]; if (lat > 60 && lon < 60) [lat, lon] = [lon, lat];
    return lon >= b[0] - 0.02 && lon <= b[2] + 0.02 && lat >= b[1] - 0.02 && lat <= b[3] + 0.02 ? [lat, lon] : 'outside';
  }
  function keyIndex(d) {
    d.areas.forEach(a => { a.k = `${norm(a[0])} ${norm(a[1])}`; }); d.streets.forEach(s => { s.k = `${norm(s[0])} ${norm(s[1])}`; });
    d.pois.forEach(p => { p.k = norm(p[0]); }); (d.outside || []).forEach(o => { o.k = `${norm(o[0])} ${norm(o[1])}`; }); return d;
  }
  // search core: end
  const what = s => { s = String(s).replace(/^an? /, ''); return s.charAt(0).toUpperCase() + s.slice(1); };
  let index = null, hits = [], sel = -1, searchT = 0, spot = null;
  const loadIndex = () => index || (index = fetch(CFG.search).then(r => r.json()).then(keyIndex));
  const KIND = { suburb: 'Neighbourhood', neighbourhood: 'Neighbourhood', quarter: 'Neighbourhood', village: 'Village', hamlet: 'Village', town: 'Town' };
  const ROW = {
    place: p => ({ kind: 'place', p, title: pname(p), sub: `${pother(p)} · ${p.area}` }),
    outside: o => ({ kind: 'none', title: t('outside'), sub: (ta ? [o[1], o[0]] : o).join(' · ') }),
    area: a => ({ kind: 'area', title: a[0], sub: [a[1], t(KIND[a[2]] || 'Area')].filter(Boolean).join(' · '), x: a[3], y: a[4], z: 0.5 }),
    street: s => ({ kind: 'street', title: s[0], sub: [s[5] || t('Street'), s[1]].filter(Boolean).join(' · '), x: s[3], y: s[4], z: 1.0 }),
    poi: p => ({ kind: 'poi', title: p[0], sub: [what(p[1]), p[4]].filter(Boolean).join(' · '), x: p[2], y: p[3], z: 1 }),
  };
  async function runSearch() {
    const raw = input.value.trim(), q = norm(raw); sel = -1;
    if (!q || !D) { hits = []; results.hidden = true; return; }
    const out = [], ll = coords(raw, D.geo.bbox);
    if (ll === 'outside') out.push({ kind: 'none', title: t('outside'), sub: t('covers') });
    else if (ll) {
      const [lat, lon] = ll, [x, y] = ll2px(lon, lat);
      out.push({ kind: 'coord', title: `${lat.toFixed(5)}, ${lon.toFixed(5)}`, sub: t('goCoords'), x, y, z: 1 });
    }
    hits = out.concat(take(D.places, q, 4).map(ROW.place)); render();      // the places at once, the rest once the index is here
    const ix = await loadIndex(); if (norm(input.value.trim()) !== q) return;
    hits = out.concat(matches(q, D.places, ix).map(([kind, e]) => ROW[kind](e))); render();
  }
  function render() {
    results.hidden = false;
    results.innerHTML = hits.length ? hits.map((h, i) => `<button class="row" type="button" role="option" id="hit${i}" aria-selected="${i === sel}" data-i="${i}">
      ${h.kind === 'place' ? `<span class="num">${h.p.n}</span>` : icon({ street: 'road', poi: 'poi', area: 'area' }[h.kind] || 'target')}
      <span class="t"><b>${esc(h.title)}</b><span>${esc(h.sub)}</span></span></button>`).join('')
      : `<div class="empty">${t('noMatch')}</div>`;
    input.setAttribute('aria-activedescendant', sel >= 0 ? `hit${sel}` : '');
  }
  function clearSpot() { if (spot) { v.removeOverlay(spot); spot = null; } }
  function pick(h) {
    if (!h || h.kind === 'none') return;
    closeSearch(); input.blur();
    if (h.kind === 'place') return openPlace(h.p);
    if (!strip.hidden) closePlaces();
    clearSpot(); spot = document.createElement('div'); spot.className = 'spot'; spot.innerHTML = `<b>${esc(h.title)}</b><i></i><u></u>`;
    v.addOverlay({ element: spot, location: base().imageToViewportCoordinates(h.x, h.y), placement: OpenSeadragon.Placement.BOTTOM });
    flyTo(h.x, h.y, fit(h.z));
  }
  // myreports.js opens its panel in the dock (in place of the places, as About does, and out of focus mode), marks a report's spot and says its news through these
  window.icUi = { dock: (mode, html) => { setFocus(false); if (!strip.hidden) closePlaces(); showDock(mode, html); }, toast, pick, icon,
    places: () => (D ? D.places : []),                                                    // metro.js: the places a train passes
    fly: flyTo, flying: () => !!flight, clear: () => { if (!strip.hidden) closePlaces(); if (!dock.hidden) closeDock(); } };   // metro.js: fly to a train, and clear the stage for the ride
  function openSearch() { document.body.classList.add('searching'); input.focus(); if (input.value) runSearch(); }
  function closeSearch() { results.hidden = true; document.body.classList.remove('searching'); }
  input.addEventListener('focus', () => { loadIndex(); if (input.value.trim()) runSearch(); });
  input.addEventListener('input', () => { clearTimeout(searchT); searchT = setTimeout(runSearch, 110); });
  input.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (!hits.length) return; sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + hits.length) % hits.length; render(); }
    if (e.key === 'Escape') { e.stopPropagation(); closeSearch(); input.blur(); }
  });
  $('.search').addEventListener('submit', e => { e.preventDefault(); pick(hits[sel] || hits.find(h => h.kind !== 'none')); });
  results.addEventListener('click', e => { const b = e.target.closest('.row'); if (b) pick(hits[+b.dataset.i]); });
  let dismissed = false;       // this press closed the search, so its click doesn't also start focus mode
  document.addEventListener('pointerdown', e => {
    if (e.target.closest('.topright')) return;
    dismissed = !results.hidden || document.activeElement === input;
    results.hidden = true; if (!input.value) document.body.classList.remove('searching');
  });

  // ---------------------------------------------------------------- focus mode: a click on the map hides every widget, the next brings them back
  const focused = () => document.body.classList.contains('focus');
  function setFocus(on) {
    if (on === focused()) return;
    document.body.classList.toggle('focus', on);
    if (on && !store.get('ic-focus')) { store.set('ic-focus', '1'); toast(t('focusHint')); }
  }
  let pressAt = null;          // where this press began: a click held long, or one that slips a few pixels, still boards a train
  v.addHandler('canvas-press', e => { pressAt = e.position; });
  v.addHandler('canvas-click', e => {
    if ($('#map').matches('.reporting, .memories') || e.originalEvent.target.closest('.pin, .rep-pin, .mem-pin')) return;
    const still = e.quick || (!!pressAt && Math.hypot(e.position.x - pressAt.x, e.position.y - pressAt.y) <= 10);
    if (still && ((window.icFlights && window.icFlights.click(e.position))     // the click picked a plane (flights.js),
        || (window.icMetro && window.icMetro.click(e.position))                // boarded a train or picked a station (metro.js)
        || (window.icBus && window.icBus.click(e.position)))) {                // or picked a bus (bus.js)
      dismissed = false; if (mobile() && !strip.hidden) closePlaces();         // on a phone the places carousel makes way for its card
      return;
    }
    if (!e.quick) return;
    if (dismissed) { dismissed = false; return; }
    setFocus(!focused());
  });

  addEventListener('keydown', e => {
    if (e.target.matches('input, textarea') || e.metaKey || e.ctrlKey || e.altKey) return;
    if (focused() && ['/', 'p', 'P', 'r', 'R', 'Escape'].includes(e.key)) { setFocus(false); if (e.key === 'Escape') return; }   // these open a widget, so the widgets come back
    if (e.key === '/') { e.preventDefault(); openSearch(); }
    else if (e.key === 'p' || e.key === 'P') tool('places').click();
    else if (e.key === 'l' || e.key === 'L') { if (!tool('layer').hidden) setLayer(!aiOn); }
    else if (e.key === 'n' || e.key === 'N') setLabels(!labelsOn);
    else if ((e.key === 'f' || e.key === 'F') && !tool('full').hidden) tool('full').click();
    else if ((e.key === 'm' || e.key === 'M') && METRO && !tool('metro').hidden) tool('metro').click();
    else if ((e.key === 'b' || e.key === 'B') && BUS && !tool('bus').hidden) tool('bus').click();
    else if ((e.key === 't' || e.key === 'T') && FLIGHTS) tool('flights').click();
    else if (e.key === 'Escape') { if (!results.hidden) closeSearch(); else if (spot) clearSpot(); else if (!dock.hidden) closeDock(); else if (!strip.hidden) closePlaces(); else if (window.icFlights && window.icFlights.leave()) return; else if (window.icBus && window.icBus.leave()) return; else if (window.icMetro) window.icMetro.leave(); }
  });

  // ---------------------------------------------------------------- visitors (needs /api/presence; hidden without it)
  const pres = $('.presence');
  let counts = null, sid = store.get('ic-sid');
  if (!sid) { sid = (crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2) + Date.now().toString(36)); store.set('ic-sid', sid); }
  function drawPresence() {
    if (!counts) return; pres.hidden = false;
    const f = n => n.toLocaleString('en-IN');           // Indian grouping: 1,23,456
    pres.querySelector('span').innerHTML = `<b>${f(counts.live)}</b> ${t('hereNow')} <i class="sep">·</i> <b>${f(counts.total)}</b> ${t(counts.total === 1 ? 'visitor' : 'visitors')}`;
    pres.classList.toggle('live', counts.live > 0); pres.title = t('presenceTip');
  }
  function beat() {
    if (document.hidden) return;
    fetch('/api/presence', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ sid }) })
      .then(r => r.ok ? r.json() : null).then(c => { if (c && Number.isFinite(c.total)) { counts = c; drawPresence(); } }).catch(() => {});
  }
  beat(); setInterval(beat, 30000); document.addEventListener('visibilitychange', beat);
})();
