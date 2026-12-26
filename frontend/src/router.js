import { createRouter, createWebHistory } from "vue-router";
import HomeView from "./views/HomeView.vue";
import SalesFormsView from "./views/SalesFormsView.vue";
import CustomersView from "./views/CustomersView.vue";
import StockView from "./views/StockView.vue";
import DeliveriesView from "./views/DeliveriesView.vue";
import ProductsView from "./views/ProductsView.vue";
import UsersView from "./views/UsersView.vue";
import SettingsView from "./views/SettingsView.vue";
import ComingSoonView from "./views/ComingSoonView.vue";

const routes = [
  { path: "/", name: "home", component: HomeView, meta: { title: "Hem", nav: "home" } },
  { path: "/forsaljning", name: "sales", component: SalesFormsView, meta: { title: "Försäljning", nav: "sales" } },
  { path: "/kunder", name: "customers", component: CustomersView, meta: { title: "Kunder", nav: "customers" } },
  {
    path: "/karta",
    name: "map",
    component: ComingSoonView,
    meta: { title: "Karta & besök", nav: "map", phase: "Fas 5", description: "Kundpunkter, verifierad geokodning och ruttplanering kopplas på i Fas 5." },
  },
  { path: "/lager", name: "stock", component: StockView, meta: { title: "Lager", nav: "stock" } },
  { path: "/leveranser", name: "deliveries", component: DeliveriesView, meta: { title: "Att leverera", nav: "deliveries" } },
  { path: "/produkter", name: "products", component: ProductsView, meta: { title: "Produkter & priser", nav: "products" } },
  {
    path: "/rapporter",
    name: "reports",
    component: ComingSoonView,
    meta: { title: "Rapporter", nav: "reports", phase: "Fas 5", description: "Order- och försäljningsrapporter (SEK/DKK separat), kolumnval, sparade vyer och Excel-export byggs i Fas 5." },
  },
  {
    path: "/dokument",
    name: "templates",
    component: ComingSoonView,
    meta: { title: "Dokument & utskick", nav: "templates", phase: "Fas 4", description: "No-code PDF-layout, e-postredigerare (SV/DA) och händelseregler byggs i Fas 4." },
  },
  {
    path: "/utskick",
    name: "email_history",
    component: ComingSoonView,
    meta: { title: "Utskickshistorik", nav: "email_history", phase: "Fas 4", description: "E-postkö, mottagarlogg och idempotent omförsök byggs i Fas 4." },
  },
  { path: "/anvandare", name: "users", component: UsersView, meta: { title: "Användare", nav: "users" } },
  { path: "/installningar", name: "settings", component: SettingsView, meta: { title: "Inställningar", nav: "settings" } },
  { path: "/:pathMatch(.*)*", redirect: "/" },
];

export const router = createRouter({
  history: createWebHistory("/crm/"),
  routes,
});
