import { createApp } from 'vue'
import { createPinia } from 'pinia'
import './styles/variables.css'
import './style.css'
import App from './App.vue'
import router from './router'
import { disableNumberInputWheel } from './utils/disableNumberInputWheel'

disableNumberInputWheel()

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.mount('#app')
