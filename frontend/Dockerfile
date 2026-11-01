FROM node:22-slim
WORKDIR /app
COPY package*.json ./
RUN npm install
COPY . .
ENV API_PROXY_TARGET=http://api:8000
CMD ["npm","run","dev"]
