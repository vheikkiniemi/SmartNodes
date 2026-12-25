FROM node:24-alpine

WORKDIR /usr/src/app

COPY package*.json ./

#RUN npm ci
RUN npm install --omit=dev

COPY . .

CMD ["node", "server.js"]
