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
