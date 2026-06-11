import axios from 'axios'
import i18n from '@/i18n/index.js'

const http = axios.create({
  baseURL: '/api',
  timeout: 15000,
})

http.interceptors.response.use(
  res => res.data,
  err => {
    const msg = err.response?.data?.detail || err.message || i18n.global.t('common.requestFailed')
    return Promise.reject(new Error(msg))
  }
)

export default http
