import { Navigate, Outlet, Route, Routes, useLocation } from "react-router";
import { Botao, BotaoLink } from "@/components/Botao";
import { Carregando, Erro, Vazio } from "@/components/Estado";
import { Menu } from "@/components/Menu";
import { SessaoProvider, useSessao } from "@/lib/sessao";
import { Assistente } from "@/paginas/Assistente";
import { Carteira } from "@/paginas/Carteira";
import { Cliente } from "@/paginas/Cliente";
import { Clientes } from "@/paginas/Clientes";
import { Escritorio } from "@/paginas/Escritorio";
import { Guia } from "@/paginas/Guia";
import { ImportarClientes } from "@/paginas/ImportarClientes";
import { ImportarRegras } from "@/paginas/ImportarRegras";
import { Login } from "@/paginas/Login";
import { Noticias } from "@/paginas/Noticias";
import { Parecer } from "@/paginas/Parecer";
import { Pareceres } from "@/paginas/Pareceres";
import { Tarefas } from "@/paginas/Tarefas";
import { Workflow } from "@/paginas/Workflow";
import { Workflows } from "@/paginas/Workflows";

/** Só mostra as páginas do app a quem entrou. Quem protege os dados é o servidor, em cada pedido. */
function Protegido() {
  const { estado, usuario, falha, recarregar } = useSessao();
  const { pathname, search } = useLocation();
  if (estado === "carregando") return <Carregando texto="Abrindo o Agentico" />;
  if (estado === "falhou") {
    return (
      <Erro titulo="Não foi possível abrir o Agentico" detalhe={falha}>
        <Botao variante="contorno" onClick={recarregar}>Tentar de novo</Botao>
      </Erro>
    );
  }
  if (!usuario) return <Navigate to="/login" replace state={{ de: pathname + search }} />;
  return (
    <div className="app">
      <a href="#conteudo" className="pular">
        Pular para o conteúdo
      </a>
      <Menu />
      <main id="conteudo" className="principal" tabIndex={-1}>
        <Outlet />
      </main>
    </div>
  );
}

export function NaoEncontrada() {
  return (
    <div className="conteudo">
      <title>Página não encontrada · Agentico</title>
      <Vazio titulo="Página não encontrada">
        <BotaoLink href="/" variante="contorno">Ir para a Carteira</BotaoLink>
      </Vazio>
    </div>
  );
}

export function App() {
  return (
    <SessaoProvider>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route element={<Protegido />}>
          <Route index element={<Carteira />} />
          <Route path="/tarefas" element={<Tarefas />} />
          <Route path="/assistente" element={<Assistente />} />
          <Route path="/noticias" element={<Noticias />} />
          <Route path="/workflows" element={<Workflows />} />
          <Route path="/workflows/:id" element={<Workflow />} />
          <Route path="/clientes" element={<Clientes />} />
          <Route path="/clientes/importar" element={<ImportarClientes />} />
          <Route path="/clientes/:id" element={<Cliente />} />
          <Route path="/regras/importar" element={<ImportarRegras />} />
          <Route path="/escritorio" element={<Escritorio />} />
          <Route path="/pareceres" element={<Pareceres />} />
          <Route path="/pareceres/:id" element={<Parecer />} />
          <Route path="/design" element={<Guia />} />
          <Route path="*" element={<NaoEncontrada />} />
        </Route>
      </Routes>
    </SessaoProvider>
  );
}
