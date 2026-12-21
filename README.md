# Entre Páginas — Biblioteca Virtual

<<<<<<< HEAD
Sistema web MVC para gerenciar um acervo de livros. Permite administrar livros, pesquisar o catálogo, solicitar empréstimos e acompanhar aprovações e devoluções.
=======
Sistema web MVC para gerenciar um acervo de livros. Permite cadastrar, consultar, editar e remover livros, pesquisar por título, autor ou gênero e filtrar títulos disponíveis ou em leitura.
>>>>>>> 5c9da4842ebb8e401e5dc7bf4665b16820d6d2d4

## Requisitos

- Python 3.9 ou superior.
<<<<<<< HEAD
- Flask 3.x.

Instale as dependências na pasta do projeto:

```powershell
py -m pip install -r requirements.txt
```

## Como executar

Configure uma chave de sessão e as credenciais iniciais do administrador. As duas variáveis do administrador são obrigatórias para iniciar a aplicação. Use uma senha única e forte; ela não é definida no código:

```powershell
$env:BIBLIOTECA_SECRET_KEY = "<chave-secreta-aleatoria>"
$env:BIBLIOTECA_ADMIN_EMAIL = "admin@seudominio.com"
$env:BIBLIOTECA_ADMIN_PASSWORD = "<senha-forte-com-pelo-menos-10-caracteres>"
```

O administrador é criado/atualizado no banco na inicialização. A conta administrativa configurada recebe o perfil `admin`; novos cadastros recebem o perfil `user`.

=======
- Não são necessárias dependências externas: o servidor HTTP, a API e a persistência usam a biblioteca padrão do Python e SQLite.

## Como executar

>>>>>>> 5c9da4842ebb8e401e5dc7bf4665b16820d6d2d4
Na pasta do projeto, execute:

```powershell
py app.py
```

Abra <http://127.0.0.1:8000>. O banco SQLite é criado automaticamente em `data/biblioteca.db`, com alguns livros de exemplo. Para encerrar o servidor, pressione `Ctrl+C`.

Para mudar a porta ou o endereço:

```powershell
$env:BIBLIOTECA_PORT = "8080"
$env:BIBLIOTECA_HOST = "127.0.0.1"
py app.py
```

Para escolher outro caminho para o arquivo do banco de dados, defina `BIBLIOTECA_DB_PATH`.

<<<<<<< HEAD
## Autenticação e permissões

- Acesse `/login` para entrar ou `/register` para criar uma conta de leitor.
- Senhas são armazenadas com hash, e os formulários e operações de escrita da API usam proteção CSRF.
- Leitores podem pesquisar o acervo, solicitar livros disponíveis e cancelar a própria solicitação enquanto ela estiver pendente. Cada livro aceita uma solicitação ativa por vez; ela fica pendente até o administrador aprovar ou recusar.
- Em “Minhas solicitações”, o leitor pode ocultar ou apagar seu histórico encerrado. Ocultar é uma preferência local do navegador; apagar remove apenas pedidos recusados, cancelados ou devolvidos. Pedidos pendentes e empréstimos em andamento são preservados.
- Ao aprovar, o livro passa para “Em leitura”. O leitor pode devolvê-lo em “Minhas solicitações”; o administrador também pode registrar a devolução. Solicitações e empréstimos ativos impedem a remoção ou alteração indevida da disponibilidade do livro.
- Apenas o administrador pode cadastrar, editar ou remover livros, além de aprovar ou recusar solicitações.
- Configure `BIBLIOTECA_COOKIE_SECURE=true` quando servir a aplicação por HTTPS. Em produção, defina `BIBLIOTECA_SECRET_KEY` com um segredo estável e mantenha as credenciais administrativas em um gerenciador de segredos.

## Arquitetura MVC

- **Model** (`models/book.py` e `models/book_repository.py`): representa os livros e gerencia a persistência em SQLite.
- **Usuários** (`models/user_repository.py`): persiste contas, hashes de senha e perfis.
- **Controller** (`controllers/book_controller.py`): valida entradas, aplica filtros e conecta as rotas às operações do modelo.
- **Views** (`templates/` e `static/`): páginas de login/cadastro, catálogo, estilos e JavaScript.
- **Aplicação Flask** (`app.py`): autentica sessões, aplica permissões, entrega as páginas e expõe a API HTTP com cabeçalhos de segurança.

Também é possível iniciar com a CLI do Flask:

```powershell
py -m flask --app app run
```
=======
## Arquitetura MVC

- **Model** (`models/book.py` e `models/book_repository.py`): representa os livros e gerencia a persistência em SQLite.
- **Controller** (`controllers/book_controller.py`): valida entradas, aplica filtros e conecta as rotas às operações do modelo.
- **View** (`static/pagina-inicial.html`, `static/estilos.css` e `static/aplicacao.js`): interface responsiva para o catálogo e os formulários de cadastro, edição e remoção.
- **Servidor** (`app.py`): entrega a interface estática e expõe a API HTTP.
>>>>>>> 5c9da4842ebb8e401e5dc7bf4665b16820d6d2d4

## API

Todas as respostas da API usam JSON. Os campos do livro são `title`, `author`, `genre`, `year`, `isbn`, `description` e `status`; a disponibilidade aceita `available` ou `borrowed`.

| Método | Rota | Operação |
|---|---|---|
| `GET` | `/api/books` | Consulta o acervo |
| `GET` | `/api/books?search=termo&genre=Romance&status=available` | Pesquisa e filtra livros |
| `GET` | `/api/books/{id}` | Consulta um livro |
| `POST` | `/api/books` | Cadastra um livro |
| `PUT` | `/api/books/{id}` | Edita um livro |
| `DELETE` | `/api/books/{id}` | Remove um livro |
<<<<<<< HEAD
| `GET` | `/api/my-loan-requests` | Consulta solicitações do leitor autenticado |
| `DELETE` | `/api/my-loan-requests/history` | Apaga o histórico encerrado do leitor autenticado |
| `GET` | `/api/loan-requests` | Consulta solicitações de todos os leitores (administrador) |
| `POST` | `/api/books/{id}/loan-requests` | Solicita empréstimo (leitor) |
| `PUT` | `/api/loan-requests/{id}` | Aprova/recusa (administrador); devolve ou cancela o próprio pedido (leitor) |
=======
>>>>>>> 5c9da4842ebb8e401e5dc7bf4665b16820d6d2d4

O ISBN é opcional, mas não pode se repetir. Título, autor, gênero, ano e disponibilidade são obrigatórios.

## Testes

```powershell
py -m unittest discover -s tests -v
```
