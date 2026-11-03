// Шрифты лежат в пакете и попадают в сборку: у узлов нет интернета.
import "@fontsource/ibm-plex-sans/latin-400.css";
import "@fontsource/ibm-plex-sans/cyrillic-400.css";
import "@fontsource/ibm-plex-sans/latin-500.css";
import "@fontsource/ibm-plex-sans/cyrillic-500.css";
import "@fontsource/ibm-plex-sans/latin-600.css";
import "@fontsource/ibm-plex-sans/cyrillic-600.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/cyrillic-400.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import { createApp } from "vue";
import App from "./App.vue";
import "./style.css";
import { loadBrand } from "./branding";
import { startTableCards } from "./tableCards";

createApp(App).mount("#app");
startTableCards();
void loadBrand();
