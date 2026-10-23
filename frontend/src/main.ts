import { createApp } from 'vue'; import { createPinia } from 'pinia'; import { createRouter, createWebHistory } from 'vue-router'; import App from './App.vue';
import 'element-plus/dist/index.css';
const routes=[{path:'/',component:()=>import('./pages/Workspace.vue')},{path:'/resumes',component:()=>import('./pages/Resumes.vue')},{path:'/jobs',component:()=>import('./pages/Jobs.vue')},{path:'/suggestions',component:()=>import('./pages/Suggestions.vue')},{path:'/documents',component:()=>import('./pages/Documents.vue')},{path:'/applications',component:()=>import('./pages/Applications.vue')},{path:'/settings',component:()=>import('./pages/Settings.vue')}];
createApp(App).use(createPinia()).use(createRouter({history:createWebHistory(),routes})).mount('#app');
