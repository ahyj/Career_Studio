import { createApp } from 'vue'; import { createPinia } from 'pinia'; import { createRouter, createWebHistory } from 'vue-router'; import App from './App.vue';
const routes=[{path:'/',component:()=>import('./pages/Workspace.vue')},{path:'/resumes',component:()=>import('./pages/Resumes.vue')},{path:'/jobs',component:()=>import('./pages/Jobs.vue')},{path:'/suggestions',component:()=>import('./pages/Suggestions.vue')}];
createApp(App).use(createPinia()).use(createRouter({history:createWebHistory(),routes})).mount('#app');
