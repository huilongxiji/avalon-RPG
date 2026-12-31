import { createRouter, createWebHistory } from 'vue-router'
import MainLayout from '@/layouts/MainLayout.vue'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      component: () => import('@/views/auth/LoginView.vue'),
      meta: { title: '登录', public: true },
    },
    {
      path: '/',
      component: MainLayout,
      children: [
        { path: '', redirect: '/dashboard' },
        {
          path: 'dashboard',
          component: () => import('@/views/dashboard/DashboardView.vue'),
          meta: { title: '运行概览' },
        },
        { path: 'stats', redirect: { path: '/dashboard', hash: '#statistics' } },
        { path: 'system', redirect: { path: '/dashboard', hash: '#system' } },

        // 核心内容工作台
        {
          path: 'items/:id?',
          component: () => import('@/views/items/ItemsView.vue'),
          meta: { title: '装备与效果工坊' },
        },
        {
          path: 'dungeons',
          component: () => import('@/views/dungeons/DungeonWorkbenchView.vue'),
          meta: { title: '副本与怪物编排' },
        },
        { path: 'monsters', redirect: { path: '/dungeons', query: { tab: 'monsters' } } },
        { path: 'drops', redirect: { path: '/dungeons', query: { tab: 'monsters' } } },

        // 规则积木库
        {
          path: 'formulas',
          component: () => import('@/views/formulas/MechanicsHubView.vue'),
          meta: { title: '公式与机制库' },
        },
        { path: 'effects', redirect: { path: '/formulas', query: { tab: 'effects' } } },
        { path: 'stacks', redirect: { path: '/formulas', query: { tab: 'stacks' } } },
        { path: 'sets', redirect: { path: '/formulas', query: { tab: 'sets' } } },

        {
          path: 'props',
          component: () => import('@/views/rules/PropsHubView.vue'),
          meta: { title: '道具与合成配方' },
        },
        { path: 'recipes', redirect: { path: '/props', query: { tab: 'recipes' } } },
        { path: 'prop-recipes', redirect: { path: '/props', query: { tab: 'prop_recipes' } } },
        {
          path: 'shop',
          component: () => import('@/views/shop/ShopView.vue'),
          meta: { title: '商城管理' },
        },

        // 赞助权益
        {
          path: 'sponsor',
          component: () => import('@/views/sponsor/SponsorView.vue'),
          meta: { title: '赞助卡与定制宝石' },
        },
        {
          path: 'sponsor/gems',
          component: () => import('@/views/sponsor/GemsView.vue'),
          meta: { title: '定制宝石管理' },
        },

        // 全局设置与权限
        {
          path: 'settings',
          component: () => import('@/views/settings/SettingsView.vue'),
          meta: { title: '全局规则与世界 BOSS' },
        },
        {
          path: 'users',
          component: () => import('@/views/users/UsersView.vue'),
          meta: { title: '账号管理' },
        },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  await auth.restore()
  if (!to.meta.public && !auth.isAdmin) return { path: '/login', query: { redirect: to.fullPath } }
  if (to.meta.public && auth.isAdmin) return '/dashboard'
})
router.afterEach((to) => {
  document.title = `${to.meta.title ?? '规则工作台'} · 阿瓦隆`
})

export default router
