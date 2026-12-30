import axios from 'axios'

const http = axios.create({ baseURL: '/', timeout: 30000 })

http.interceptors.response.use(
  (resp) => {
    const body = resp.data
    if (body && typeof body === 'object' && 'code' in body) {
      if (body.code === 0) return body.data
      return Promise.reject(new Error(body.message || '请求失败'))
    }
    return body
  },
  (err) => {
    const detail = err.response?.data?.detail
    const msg = typeof detail === 'string' ? detail : (detail ? JSON.stringify(detail) : (err.message || '网络异常'))
    return Promise.reject(new Error(msg))
  }
)

export default http
