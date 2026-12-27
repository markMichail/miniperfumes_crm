import { createRouter, createWebHistory } from "vue-router";
import HomeView from "./views/HomeView.vue";
import SalesFormsView from "./views/SalesFormsView.vue";
import CustomersView from "./views/CustomersView.vue";
import MapRoutesView from "./views/MapRoutesView.vue";
import StockView from "./views/StockView.vue";
import DeliveriesView from "./views/DeliveriesView.vue";
import ProductsView from "./views/ProductsView.vue";
import ReportsView from "./views/ReportsView.vue";
import TemplatesStudioView from "./views/TemplatesStudioView.vue";
import EmailHistoryView from "./views/EmailHistoryView.vue";
import UsersView from "./views/UsersView.vue";
import SettingsView from "./views/SettingsView.vue";

const routes = [
  { path: "/", name: "home", component: HomeView, meta: { title: "Hem", nav: "home" } },
  { path: "/forsaljning", name: "sales", component: SalesFormsView, meta: { title: "Försäljning", nav: "sales" } },
  { path: "/kunder", name: "customers", component: CustomersView, meta: { title: "Kunder", nav: "customers" } },
  { path: "/karta", name: "map", component: MapRoutesView, meta: { title: "Karta & besök", nav: "map" } },
  { path: "/lager", name: "stock", component: StockView, meta: { title: "Lager", nav: "stock" } },
  { path: "/leveranser", name: "deliveries", component: DeliveriesView, meta: { title: "Att leverera", nav: "deliveries" } },
  { path: "/produkter", name: "products", component: ProductsView, meta: { title: "Produkter & priser", nav: "products" } },
  { path: "/rapporter", name: "reports", component: ReportsView, meta: { title: "Rapporter", nav: "reports" } },
  { path: "/dokument", name: "templates", component: TemplatesStudioView, meta: { title: "Dokument & utskick", nav: "templates" } },
  { path: "/utskick", name: "email_history", component: EmailHistoryView, meta: { title: "Utskickshistorik", nav: "email_history" } },
  { path: "/anvandare", name: "users", component: UsersView, meta: { title: "Användare", nav: "users" } },
  { path: "/installningar", name: "settings", component: SettingsView, meta: { title: "Inställningar", nav: "settings" } },
  { path: "/:pathMatch(.*)*", redirect: "/" },
];

export const router = createRouter({
  history: createWebHistory("/crm/"),
  routes,
});