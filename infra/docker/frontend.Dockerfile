FROM node:22-alpine

WORKDIR /app

COPY package*.json ./
RUN if [ -f package.json ]; then npm install; fi

COPY . .

EXPOSE 3000
CMD ["sh", "-c", "if [ -f package.json ]; then npm run dev; else node -e 'require(\"http\").createServer((_,res)=>res.end(\"SchemeMatch Frontend Placeholder\")).listen(3000)'; fi"]
