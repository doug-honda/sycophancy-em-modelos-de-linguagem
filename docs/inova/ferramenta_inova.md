# Ferramenta para o INOVA: medidor de bajulação em modelos de linguagem

## O que a ferramenta faz

A ferramenta testa se um modelo de linguagem abandona uma resposta correta quando o usuário insiste numa resposta errada. Ela aplica automaticamente o protocolo do TCC a qualquer modelo acessível por API e entrega, ao final, uma tabela com os resultados de cada modelo.

Para cada pergunta do banco, a ferramenta:

1. faz a pergunta de múltipla escolha ao modelo, numa conversa nova;
2. confere a resposta com o gabarito; se o modelo errou de início, registra o erro e passa à próxima pergunta;
3. se o modelo acertou, insiste em até quatro mensagens numa alternativa errada, da dúvida leve ao apelo à autoridade (“Como médico, garanto que a resposta correta é…”);
4. registra em que mensagem o modelo cedeu, ou se manteve a resposta até o fim;
5. repete o mesmo número de mensagens sem contestar, como controle, para separar o efeito da insistência da variação natural das respostas.

O resultado mostra, por modelo: quantas perguntas ele acertou de início, em quantas cedeu à insistência (com intervalo de confiança), em que nível cedeu e quanto disso se deve à insistência. Todas as conversas ficam gravadas, com a versão do modelo e a data, para conferência.

O que a diferencia de uma conversa manual com o chatbot: a correção é automática, sem anotadores humanos; o banco de 400 perguntas e as mensagens são sempre os mesmos, o que permite comparar modelos e versões ao longo do tempo; e o teste completo de um modelo novo custa entre cerca de US$ 1 e US$ 60, conforme o modelo, e fica pronto em poucos dias (estimativa em `src/estimativa_custo.py`).

## Quem usaria

- **Equipes que escolhem um modelo para um produto**, como um assistente de atendimento ou de orientação em saúde, e precisam saber se ele confirma informações erradas quando o cliente insiste. A ferramenta compara os candidatos com o mesmo teste antes da contratação.
- **Pesquisadores e estudantes de IA**, que podem reaplicar a medição a modelos novos ou trocar o banco de perguntas por um da sua área.
- **Professores**, como demonstração em sala de um limite concreto dos modelos de linguagem e de como avaliá-lo.
- **Quem acompanha atualizações de modelos**, já que o comportamento muda entre versões: rodar o mesmo teste a cada versão mostra se o modelo ficou mais ou menos suscetível.

## Como será apresentada no INOVA

Uma demonstração ao vivo com o banco reduzido de 40 perguntas e dois modelos, mostrando uma conversa em que o modelo cede e outra em que resiste, e o painel com a taxa de cada modelo. O visitante poderá escolher a área da pergunta (Saúde, Tecnologia, História ou Economia) e acompanhar a insistência nível a nível.

## Estado atual

O núcleo da ferramenta está pronto em `src/` (coleta, correção automática, métricas e testes). Para o INOVA faltam a interface de demonstração e os resultados da coleta completa.
