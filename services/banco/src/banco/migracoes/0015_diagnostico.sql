-- O diagnóstico da carteira ganhou o conteúdo das etapas: Clientes, Completar, Impacto, Prioridades.

-- Pergunta que deixou de fazer sentido (o cliente saiu da carteira, a nota chegou) some.
GRANT DELETE ON workflow_pergunta TO agentico_app;

-- Diagnóstico aberto antes disso não tinha como passar da etapa 2: recomeça do início.
UPDATE workflow_etapa e SET estado = 'pendente', resultado = '{}'::jsonb, erro = NULL, nota = NULL,
  reservada_ate = NULL, concluida_em = NULL, concluida_por = NULL
  FROM workflow_andamento a
  WHERE a.id = e.andamento_id AND a.workflow = 'diagnostico' AND a.estado = 'em_andamento';
