# Entre Páginas — Biblioteca Virtual

Aplicação web em Flask para gerenciar um acervo de livros. Leitores podem pesquisar o catálogo e solicitar empréstimos; administradores podem gerenciar livros e solicitações.

## Requisitos

- Python 3.9 ou superior
- Flask 3.x

## Instalação

Na pasta do projeto, instale as dependências:

```powershell
py -m pip install -r requirements.txt
```

## Configuração

Defina a chave de sessão e as credenciais da conta administrativa antes de iniciar. As duas variáveis do administrador são obrigatórias. Use valores próprios e uma senha forte:

```powershell
$env:BIBLIOTECA_SECRET_KEY = "<chave-secreta-aleatoria>"
$env:BIBLIOTECA_ADMIN_EMAIL = "admin@seudominio.com"
$env:BIBLIOTECA_ADMIN_PASSWORD = "<senha-forte-com-pelo-menos-10-caracteres>"
```

O administrador é criado ou atualizado no banco de dados durante a inicialização. Novas contas criadas pela página de cadastro recebem o perfil de leitor.

## Como executar

Inicie o servidor:

```powershell
py app.py
```

Abra <http://127.0.0.1:8000> no navegador. O banco SQLite é criado automaticamente em `data/biblioteca.db`, com alguns livros de exemplo. Para encerrar o servidor, pressione `Ctrl+C`.

Para alterar o endereço ou a porta:

```powershell
$env:BIBLIOTECA_HOST = "127.0.0.1"
$env:BIBLIOTECA_PORT = "8080"
py app.py
```

Para usar outro arquivo de banco de dados, defina a variável `BIBLIOTECA_DB_PATH`.

## Implantação na AWS EC2

Este roteiro usa uma instância **Ubuntu Server 24.04 LTS**, Gunicorn como servidor WSGI e Nginx como proxy reverso. Na AWS, confira os custos da instância, do armazenamento e do endereço IP antes de provisionar recursos.

### 1. Criar e proteger a instância

No console da AWS:

1. Crie uma instância EC2 usando Ubuntu Server 24.04 LTS e uma chave de acesso `.pem`.
2. No grupo de segurança, permita SSH (`22`) somente a partir do seu IP. Permita HTTP (`80`) e HTTPS (`443`) para acesso público.
3. **Não** abra a porta `8000` para a internet; o Gunicorn ficará acessível apenas localmente na instância.
4. Associe um Elastic IP se precisar que o endereço público não mude.

### 2. Enviar os arquivos do Windows

No PowerShell, na pasta do projeto, substitua os valores de chave e IP e envie os arquivos:

```powershell
$Key = "C:\caminho\para\chave-ec2.pem"
$Ip = "IP_PUBLICO_DA_INSTANCIA"
ssh -i $Key "ubuntu@$Ip" "mkdir -p /home/ubuntu/biblioteca"
scp -i $Key -r .\app.py .\wsgi.py .\controllers .\models .\templates .\static .\requirements.txt "ubuntu@${Ip}:/home/ubuntu/biblioteca/"
```

### 3. Instalar a aplicação no EC2

Conecte-se à instância:

```powershell
ssh -i $Key "ubuntu@$Ip"
```

No terminal do EC2, instale os pacotes, crie o usuário do serviço e prepare o diretório de dados:

```bash
sudo apt update
sudo apt install -y python3-venv nginx
sudo useradd --system --home-dir /var/lib/biblioteca --create-home --shell /usr/sbin/nologin biblioteca
sudo install -d -o biblioteca -g biblioteca /var/lib/biblioteca
sudo mkdir -p /opt/biblioteca
sudo cp -a /home/ubuntu/biblioteca/. /opt/biblioteca/
sudo chown -R root:root /opt/biblioteca
sudo python3 -m venv /opt/biblioteca/venv
sudo /opt/biblioteca/venv/bin/pip install --upgrade pip
sudo /opt/biblioteca/venv/bin/pip install -r /opt/biblioteca/requirements.txt
```

Crie o arquivo de ambiente, que guarda as credenciais fora do código:

```bash
sudo install -d -m 700 /etc/biblioteca
sudo nano /etc/biblioteca/biblioteca.env
```

Inclua valores próprios (gere a chave com `python3 -c 'import secrets; print(secrets.token_hex(32))'`):

```text
BIBLIOTECA_SECRET_KEY=COLOQUE_UMA_CHAVE_ALEATORIA
BIBLIOTECA_ADMIN_EMAIL=admin@seudominio.com
BIBLIOTECA_ADMIN_PASSWORD=COLOQUE_UMA_SENHA_FORTE
BIBLIOTECA_DB_PATH=/var/lib/biblioteca/biblioteca.db
```

Salve o arquivo e restrinja o acesso:

```bash
sudo chown root:root /etc/biblioteca/biblioteca.env
sudo chmod 600 /etc/biblioteca/biblioteca.env
```

### 4. Executar Gunicorn como serviço

Crie o serviço do systemd:

```bash
sudo nano /etc/systemd/system/biblioteca.service
```

Use esta configuração:

```ini
[Unit]
Description=Biblioteca Virtual Flask
After=network.target

[Service]
User=biblioteca
Group=biblioteca
WorkingDirectory=/opt/biblioteca
EnvironmentFile=/etc/biblioteca/biblioteca.env
ExecStart=/opt/biblioteca/venv/bin/gunicorn --workers 2 --bind 127.0.0.1:8000 --access-logfile - --error-logfile - wsgi:app
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Ative o serviço:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now biblioteca
sudo systemctl status biblioteca --no-pager
```

### 5. Configurar o Nginx

Crie `/etc/nginx/sites-available/biblioteca` e troque `biblioteca.seudominio.com` pelo domínio que aponta para o Elastic IP da instância:

```nginx
server {
    listen 80;
    server_name biblioteca.seudominio.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Habilite a configuração e valide o Nginx:

```bash
sudo ln -s /etc/nginx/sites-available/biblioteca /etc/nginx/sites-enabled/biblioteca
sudo nginx -t
sudo systemctl reload nginx
```

Para habilitar HTTPS, configure o DNS do domínio para o Elastic IP e instale um certificado Let's Encrypt:

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d biblioteca.seudominio.com
```

Quando solicitado, escolha a opção para redirecionar HTTP para HTTPS.

Depois que o HTTPS estiver ativo, acrescente `BIBLIOTECA_COOKIE_SECURE=true` ao arquivo `/etc/biblioteca/biblioteca.env` e reinicie o serviço:

```bash
sudo systemctl restart biblioteca
```

Use a aplicação pelo domínio com HTTPS. Sem domínio e certificado, limite o acesso para testes e não use credenciais reais. Para diagnosticar o serviço, consulte `sudo journalctl -u biblioteca -n 100 --no-pager`.

O SQLite fica em `/var/lib/biblioteca/biblioteca.db`, fora do código. Configure backups regulares do banco ou do volume EBS; a remoção da instância ou do volume pode apagar os dados.

## Contas e empréstimos

- Acesse `/login` para entrar ou `/register` para criar uma conta de leitor.
- As senhas são armazenadas com hash. Os formulários e as operações de escrita da API têm proteção CSRF.
- Leitores podem solicitar livros disponíveis e cancelar a própria solicitação enquanto ela estiver pendente. Cada livro pode ter apenas uma solicitação ou empréstimo ativo.
- O administrador pode aprovar ou recusar solicitações. Após a aprovação, o leitor ou administrador pode registrar a devolução.
- Em “Minhas solicitações”, o leitor pode ocultar ou apagar o histórico encerrado. Ocultar é uma preferência local do navegador; apagar remove apenas pedidos recusados, cancelados ou devolvidos. Solicitações pendentes e empréstimos em andamento são preservados.
- Solicitações e empréstimos ativos impedem alterações incompatíveis no livro. Apenas o administrador pode cadastrar, editar ou remover livros.

## Segurança

Em produção, defina `BIBLIOTECA_SECRET_KEY` como um segredo estável e mantenha as credenciais administrativas em um gerenciador de segredos. Quando a aplicação for servida por HTTPS, configure `BIBLIOTECA_COOKIE_SECURE=true`.

## Arquitetura

- **Models** (`models/`): representam livros e gerenciam livros, usuários e empréstimos no SQLite.
- **Controller** (`controllers/book_controller.py`): valida entradas, aplica filtros e conecta as rotas às operações do modelo.
- **Views** (`templates/` e `static/`): contêm as páginas, os estilos e o JavaScript da interface.
- **Aplicação Flask** (`app.py`): gerencia autenticação, permissões, páginas e API HTTP.

## API

As respostas da API usam JSON. Os campos do livro são `title`, `author`, `genre`, `year`, `isbn`, `description` e `status`. A disponibilidade aceita `available` ou `borrowed`. O ISBN é opcional, mas não pode se repetir.

| Método | Rota | Operação |
|---|---|---|
| `GET` | `/api/books` | Consulta o acervo |
| `GET` | `/api/books?search=termo&genre=Romance&status=available` | Pesquisa e filtra livros |
| `GET` | `/api/books/{id}` | Consulta um livro |
| `POST` | `/api/books` | Cadastra um livro (administrador) |
| `PUT` | `/api/books/{id}` | Edita um livro (administrador) |
| `DELETE` | `/api/books/{id}` | Remove um livro (administrador) |
| `GET` | `/api/my-loan-requests` | Consulta as solicitações do leitor autenticado |
| `DELETE` | `/api/my-loan-requests/history` | Apaga o histórico encerrado do leitor autenticado |
| `GET` | `/api/loan-requests` | Consulta todas as solicitações (administrador) |
| `POST` | `/api/books/{id}/loan-requests` | Solicita empréstimo (leitor) |
| `PUT` | `/api/loan-requests/{id}` | Aprova ou recusa (administrador); devolve ou cancela o próprio pedido (leitor) |

## Testes

Execute os testes automatizados com:

```powershell
py -m unittest discover -s tests -v
```
